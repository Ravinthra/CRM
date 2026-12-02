"""Authentication, Passkey (py_webauthn), TOTP (pyotp), Setup Code & QR services.

Zero OTPs or passwords are ever sent over email, SMS, or WhatsApp.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import secrets
from datetime import timedelta
from typing import Any

import pyotp
import qrcode
import qrcode.image.svg
import webauthn
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.db import transaction
from django.utils import timezone
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from apps.accounts.models import (
    ConsentRecord,
    PasskeyCredential,
    PortalType,
    SetupCodeChallenge,
    User,
    WebAuthnChallenge,
    build_internal_username,
)
from apps.core.crypto import decrypt_pii, encrypt_pii, hash_otp, verify_otp_hash
from apps.rbac.models import Role, UserRole
from apps.tenants.models import Company
from apps.tenants.services import _client_ip, record_audit_event

SETUP_CODE_TTL_HOURS = 24
WEBAUTHN_CHALLENGE_TTL_SECONDS = 300
MFA_STEP_TTL_SECONDS = 300
_SETUP_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _mfa_signer() -> TimestampSigner:
    return TimestampSigner(salt="crm-mfa-step-token")


def issue_mfa_step_token(user: User) -> str:
    return _mfa_signer().sign(f"{user.id}:{user.portal_type}")


def verify_mfa_step_token(token: str) -> User | None:
    try:
        raw = _mfa_signer().unsign(token, max_age=MFA_STEP_TTL_SECONDS)
        user_id, portal_type = raw.split(":", 1)
    except (BadSignature, SignatureExpired, ValueError):
        return None
    return (
        User.objects.select_related("company")
        .filter(id=user_id, portal_type=portal_type, is_active=True)
        .first()
    )


def generate_qr_data_uri(payload: str) -> str:
    """Render a deterministic SVG QR code data URI (zero native image library dependencies)."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    img = qr.make_image(image_factory=qrcode.image.svg.SvgPathImage)
    buf = io.BytesIO()
    img.save(buf)
    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"


def _generate_setup_code_string() -> str:
    chars = "".join(secrets.choice(_SETUP_CODE_ALPHABET) for _ in range(12))
    return f"{chars[:4]}-{chars[4:8]}-{chars[8:12]}"


def _normalize_setup_code(raw: str) -> str:
    return (raw or "").strip().upper().replace(" ", "").replace("-", "")


@transaction.atomic
def issue_setup_code(
    *,
    user: User,
    issued_by: User | None = None,
    request=None,
) -> dict[str, Any]:
    """Create a 24-hour direct-handover one-time setup code + QR (never emailed/messaged)."""
    now = timezone.now()
    SetupCodeChallenge.objects.filter(
        user=user,
        consumed_at__isnull=True,
    ).update(consumed_at=now)

    raw_code = _generate_setup_code_string()
    normalized = _normalize_setup_code(raw_code)
    challenge = SetupCodeChallenge.objects.create(
        company=user.company,
        user=user,
        issued_by=issued_by,
        portal_scope=user.portal_type,
        code_hash="",
        expires_at=now + timedelta(hours=SETUP_CODE_TTL_HOURS),
    )
    challenge.code_hash = hash_otp(normalized, str(challenge.id))
    challenge.save(update_fields=["code_hash"])

    qr_payload = json.dumps(
        {
            "portal_scope": user.portal_type,
            "company_slug": user.company.slug if user.company_id else "",
            "email": user.email,
            "setup_code": raw_code,
        }
    )
    record_audit_event(
        company=user.company,
        actor_user=issued_by or user,
        action="auth.setup_code_issued",
        module="auth",
        target_type="User",
        target_id=str(user.id),
        metadata={"portal_scope": user.portal_type, "expires_at": challenge.expires_at.isoformat()},
        request=request,
    )
    return {
        "setup_code": raw_code,
        "expires_at": challenge.expires_at.isoformat(),
        "expires_in_hours": SETUP_CODE_TTL_HOURS,
        "qr_data_uri": generate_qr_data_uri(qr_payload),
        "portal_scope": user.portal_type,
        "company_slug": user.company.slug if user.company_id else "",
    }


@transaction.atomic
def redeem_setup_code(
    *,
    email: str,
    setup_code: str,
    new_password: str,
    portal_scope: str = PortalType.STAFF,
    company: Company | None = None,
    request=None,
) -> tuple[User | None, str]:
    """Redeem a 24-hour setup code in constant time and set the user's hashed password."""
    normalized_email = (email or "").strip().lower()
    qs = User.objects.select_related("company").filter(
        email=normalized_email,
        portal_type=portal_scope,
        is_active=True,
    )
    if company is not None:
        qs = qs.filter(company=company)
    user = qs.first()
    if user is None:
        return None, "Invalid setup code or account."

    now = timezone.now()
    challenge = (
        SetupCodeChallenge.objects.select_for_update()
        .filter(user=user, consumed_at__isnull=True)
        .order_by("-created_at")
        .first()
    )
    if challenge is None:
        return None, "No active setup code found. Ask your Admin or Recruiter for a new code."
    if challenge.expires_at <= now:
        challenge.consumed_at = now
        challenge.save(update_fields=["consumed_at"])
        return None, "Setup code has expired (24-hour limit). Request a new setup code."
    if challenge.attempts >= challenge.max_attempts:
        challenge.consumed_at = now
        challenge.save(update_fields=["consumed_at"])
        return None, "Maximum setup attempts exceeded. Request a new setup code."

    normalized_code = _normalize_setup_code(setup_code)
    if not verify_otp_hash(normalized_code, str(challenge.id), challenge.code_hash):
        challenge.attempts += 1
        upd = ["attempts"]
        if challenge.attempts >= challenge.max_attempts:
            challenge.consumed_at = now
            upd.append("consumed_at")
        challenge.save(update_fields=upd)
        return None, "Invalid setup code."

    try:
        validate_password(new_password, user=user)
    except DjangoValidationError as exc:
        return None, " ".join(exc.messages)

    challenge.consumed_at = now
    challenge.save(update_fields=["consumed_at"])
    user.set_password(new_password)
    user.save(update_fields=["password", "updated_at"])

    record_audit_event(
        company=user.company,
        actor_user=user,
        action="auth.setup_code_redeemed",
        module="auth",
        target_type="User",
        target_id=str(user.id),
        request=request,
    )
    return user, ""


@transaction.atomic
def register_candidate_account(
    *,
    company: Company,
    email: str,
    full_name: str,
    password: str,
    phone: str = "",
    consent_accepted: bool = False,
    request=None,
) -> tuple[User | None, str]:
    """Register a Candidate Portal user with password + DPDP consent (zero OTP)."""
    if not consent_accepted:
        return None, "DPDP Act 2023 personal data processing consent is required."

    normalized_email = (email or "").strip().lower()
    existing = User.objects.filter(
        company=company,
        email=normalized_email,
        portal_type=PortalType.CANDIDATE,
    ).first()
    if existing is not None:
        if existing.has_usable_password():
            return None, "A candidate account with this email already exists. Please sign in."
        user = existing
        user.full_name = full_name.strip() or user.full_name
        if phone:
            user.set_phone(phone)
    else:
        user = User(
            username=build_internal_username(company.id, PortalType.CANDIDATE, normalized_email),
            company=company,
            email=normalized_email,
            full_name=full_name.strip() or normalized_email.split("@")[0].title(),
            portal_type=PortalType.CANDIDATE,
        )
        if phone:
            user.set_phone(phone)

    try:
        validate_password(password, user=user)
    except DjangoValidationError as exc:
        return None, " ".join(exc.messages)

    user.set_password(password)
    user.full_clean(exclude=["password"])
    user.save()

    candidate_role = Role.objects.filter(company=company, name="Candidate").first()
    if candidate_role is not None:
        UserRole.objects.get_or_create(company=company, user=user, role=candidate_role)

    ConsentRecord.objects.create(
        company=company,
        user=user,
        consent_type=ConsentRecord.ConsentType.DATA_USE,
        accepted=True,
        ip_address=_client_ip(request),
        user_agent=(request.META.get("HTTP_USER_AGENT", "")[:255] if request else ""),
    )

    from apps.candidates.models import Candidate

    cand = Candidate.find_by_email(company, normalized_email)
    if cand is not None and cand.portal_user_id is None:
        cand.portal_user = user
        cand.save(update_fields=["portal_user", "updated_at"])

    record_audit_event(
        company=company,
        actor_user=user,
        action="auth.candidate_registered",
        module="auth",
        target_type="User",
        target_id=str(user.id),
        request=request,
    )
    return user, ""


def begin_totp_setup(*, user: User) -> dict[str, str]:
    """Generate a pyotp TOTP secret and QR code SVG data URI for backup login."""
    secret = pyotp.random_base32()
    user.totp_secret_encrypted = encrypt_pii(secret)
    user.totp_enabled = False
    user.save(update_fields=["totp_secret_encrypted", "totp_enabled", "updated_at"])

    issuer = getattr(settings, "WEBAUTHN_RP_NAME", "Recruitment & Staffing CRM")
    provisioning_uri = pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name=issuer)
    return {
        "provisioning_uri": provisioning_uri,
        "qr_data_uri": generate_qr_data_uri(provisioning_uri),
        "manual_secret": secret,
    }


def confirm_totp_setup(*, user: User, code: str, request=None) -> tuple[bool, str]:
    """Verify the first 6-digit authenticator app code and activate TOTP backup."""
    if not user.totp_secret_encrypted:
        return False, "Authenticator setup has not been started."
    secret = decrypt_pii(user.totp_secret_encrypted)
    totp = pyotp.TOTP(secret)
    if not totp.verify((code or "").strip(), valid_window=1):
        return False, "Invalid authenticator code."
    user.totp_enabled = True
    user.totp_confirmed_at = timezone.now()
    user.save(update_fields=["totp_enabled", "totp_confirmed_at", "updated_at"])
    record_audit_event(
        company=user.company,
        actor_user=user,
        action="auth.totp_enabled",
        module="auth",
        target_type="User",
        target_id=str(user.id),
        request=request,
    )
    return True, ""


def verify_user_totp(*, user: User, code: str) -> bool:
    """Verify a pyotp authenticator code against the user's encrypted TOTP secret."""
    if not user.totp_enabled or not user.totp_secret_encrypted:
        return False
    secret = decrypt_pii(user.totp_secret_encrypted)
    return bool(pyotp.TOTP(secret).verify((code or "").strip(), valid_window=1))


def user_has_mfa(user: User) -> bool:
    return bool(user.totp_enabled or user.passkeys.filter(is_active=True).exists())


def _allowed_origins() -> list[str]:
    return list(getattr(settings, "WEBAUTHN_ALLOWED_ORIGINS", ["http://localhost:5173"]))


def _rp_id() -> str:
    return str(getattr(settings, "WEBAUTHN_RP_ID", "localhost"))


def _rp_name() -> str:
    return str(getattr(settings, "WEBAUTHN_RP_NAME", "Recruitment & Staffing CRM"))


def begin_passkey_registration(*, user: User) -> dict[str, Any]:
    """Create a DB-backed WebAuthn registration challenge via py_webauthn."""
    now = timezone.now()
    existing_creds = [
        PublicKeyCredentialDescriptor(id=base64url_to_bytes(pk.credential_id))
        for pk in user.passkeys.filter(is_active=True)
    ]
    options = webauthn.generate_registration_options(
        rp_id=_rp_id(),
        rp_name=_rp_name(),
        user_name=user.email,
        user_id=user.id.bytes,
        user_display_name=user.full_name,
        exclude_credentials=existing_creds,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.PREFERRED,
            user_verification=UserVerificationRequirement.PREFERRED,
        ),
    )
    challenge_b64 = bytes_to_base64url(options.challenge)
    chal = WebAuthnChallenge.objects.create(
        company=user.company,
        user=user,
        purpose=WebAuthnChallenge.Purpose.REGISTER,
        portal_scope=user.portal_type,
        challenge_b64=challenge_b64,
        expires_at=now + timedelta(seconds=WEBAUTHN_CHALLENGE_TTL_SECONDS),
    )
    return {
        "challenge_id": str(chal.id),
        "options": json.loads(webauthn.options_to_json(options)),
    }


@transaction.atomic
def complete_passkey_registration(
    *,
    user: User,
    challenge_id: str,
    credential: dict[str, Any] | str,
    device_label: str = "",
    request=None,
) -> PasskeyCredential:
    """Verify WebAuthn registration response via py_webauthn and persist PasskeyCredential."""
    now = timezone.now()
    chal = (
        WebAuthnChallenge.objects.select_for_update()
        .filter(
            id=challenge_id,
            user=user,
            purpose=WebAuthnChallenge.Purpose.REGISTER,
            consumed_at__isnull=True,
        )
        .first()
    )
    if chal is None or chal.expires_at <= now:
        raise DjangoValidationError("Registration challenge is invalid or expired.")

    try:
        verified = webauthn.verify_registration_response(
            credential=credential,
            expected_challenge=base64url_to_bytes(chal.challenge_b64),
            expected_rp_id=_rp_id(),
            expected_origin=_allowed_origins(),
            require_user_verification=False,
        )
    except Exception as exc:  # noqa: BLE001
        raise DjangoValidationError(f"Passkey registration verification failed: {exc}") from exc

    chal.consumed_at = now
    chal.save(update_fields=["consumed_at", "updated_at"])

    cred_id_b64 = bytes_to_base64url(verified.credential_id)
    cred_hash = hashlib.sha256(cred_id_b64.encode("utf-8")).hexdigest()
    pub_key_b64 = bytes_to_base64url(verified.credential_public_key)

    transports = []
    if isinstance(credential, dict):
        resp = credential.get("response") or {}
        if isinstance(resp, dict) and isinstance(resp.get("transports"), list):
            transports = [str(t) for t in resp["transports"][:10]]

    ua = (request.META.get("HTTP_USER_AGENT", "")[:80] if request else "").strip()
    label = (device_label or "").strip() or (f"Passkey ({ua})" if ua else "Registered Passkey")

    pk = PasskeyCredential.objects.create(
        company=user.company,
        user=user,
        credential_id=cred_id_b64,
        credential_id_hash=cred_hash,
        public_key=pub_key_b64,
        sign_count=verified.sign_count,
        transports_json=transports,
        device_label=label[:160],
        aaguid=str(getattr(verified, "aaguid", "") or "")[:64],
    )
    record_audit_event(
        company=user.company,
        actor_user=user,
        action="auth.passkey_registered",
        module="auth",
        target_type="PasskeyCredential",
        target_id=str(pk.id),
        metadata={"device_label": pk.device_label},
        request=request,
    )
    return pk


def begin_passkey_authentication(
    *,
    user: User,
    purpose: str = WebAuthnChallenge.Purpose.LOGIN,
    target_id: str = "",
) -> dict[str, Any]:
    """Generate WebAuthn authentication options scoped to user's active passkeys."""
    passkeys = list(user.passkeys.filter(is_active=True))
    if not passkeys:
        raise DjangoValidationError(
            "No passkeys registered for this account. Register a passkey in portal settings first."
        )

    allow_creds = [
        PublicKeyCredentialDescriptor(id=base64url_to_bytes(pk.credential_id)) for pk in passkeys
    ]
    options = webauthn.generate_authentication_options(
        rp_id=_rp_id(),
        allow_credentials=allow_creds,
        user_verification=UserVerificationRequirement.PREFERRED,
    )
    chal = WebAuthnChallenge.objects.create(
        company=user.company,
        user=user,
        purpose=purpose,
        portal_scope=user.portal_type,
        target_id=target_id,
        challenge_b64=bytes_to_base64url(options.challenge),
        expires_at=timezone.now() + timedelta(seconds=WEBAUTHN_CHALLENGE_TTL_SECONDS),
    )
    return {
        "challenge_id": str(chal.id),
        "options": json.loads(webauthn.options_to_json(options)),
    }


@transaction.atomic
def complete_passkey_authentication(
    *,
    challenge_id: str,
    credential: dict[str, Any] | str,
    expected_purpose: str = WebAuthnChallenge.Purpose.LOGIN,
    expected_target_id: str = "",
    expected_user: User | None = None,
    request=None,
) -> tuple[User, PasskeyCredential]:
    """Verify WebAuthn assertion via py_webauthn and update sign_count & last_used_at."""
    now = timezone.now()
    chal = (
        WebAuthnChallenge.objects.select_for_update()
        .select_related("user", "company")
        .filter(
            id=challenge_id,
            purpose=expected_purpose,
            consumed_at__isnull=True,
        )
        .first()
    )
    if chal is None or chal.expires_at <= now or chal.user is None:
        raise DjangoValidationError("Passkey challenge is invalid or expired.")
    if expected_target_id and chal.target_id != expected_target_id:
        raise DjangoValidationError("Passkey challenge target mismatch.")
    if expected_user is not None and chal.user_id != expected_user.id:
        raise DjangoValidationError("Passkey challenge belongs to a different user.")

    raw_id = credential.get("id", "") if isinstance(credential, dict) else ""
    cred_hash = hashlib.sha256(str(raw_id).encode("utf-8")).hexdigest() if raw_id else ""
    pk = (
        PasskeyCredential.objects.select_for_update()
        .filter(user=chal.user, is_active=True, credential_id_hash=cred_hash)
        .first()
    )
    if pk is None:
        raise DjangoValidationError("Unrecognized or revoked passkey credential.")

    try:
        verified = webauthn.verify_authentication_response(
            credential=credential,
            expected_challenge=base64url_to_bytes(chal.challenge_b64),
            expected_rp_id=_rp_id(),
            expected_origin=_allowed_origins(),
            credential_public_key=base64url_to_bytes(pk.public_key),
            credential_current_sign_count=pk.sign_count,
            require_user_verification=False,
        )
    except Exception as exc:  # noqa: BLE001
        raise DjangoValidationError(f"Passkey verification failed: {exc}") from exc

    chal.consumed_at = now
    chal.save(update_fields=["consumed_at", "updated_at"])

    pk.sign_count = verified.new_sign_count
    pk.last_used_at = now
    pk.save(update_fields=["sign_count", "last_used_at", "updated_at"])

    record_audit_event(
        company=chal.user.company,
        actor_user=chal.user,
        action=f"auth.passkey_{expected_purpose}_verified",
        module="auth",
        target_type="PasskeyCredential",
        target_id=str(pk.id),
        metadata={"device_label": pk.device_label},
        request=request,
    )
    return chal.user, pk
