"""Authentication and OTP challenge services (hashed, expiring, rate-limited, single-use)."""

from __future__ import annotations

import secrets
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import ConsentRecord, EmailOTPChallenge, PortalType, User
from apps.core.crypto import hash_otp, verify_otp_hash
from apps.core.messaging import dispatch_message
from apps.rbac.models import Role, UserRole
from apps.tenants.models import Company
from apps.tenants.services import record_audit_event

OTP_TTL_SECONDS = 600


def _generate_6_digit_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def request_portal_otp(
    *,
    company: Company,
    email: str,
    portal_scope: str,
    auto_provision_candidate: bool = False,
    full_name: str = "",
    phone: str = "",
    request=None,
) -> tuple[bool, EmailOTPChallenge | None]:
    """Generate a hashed single-use OTP for Client or Candidate portal login.

    Never logs plaintext OTP and never reveals user existence in client responses.
    """
    normalized_email = (email or "").strip().lower()
    user = User.objects.filter(
        company=company,
        email=normalized_email,
        portal_type=portal_scope,
        is_active=True,
    ).first()

    if user is None and auto_provision_candidate and portal_scope == PortalType.CANDIDATE:
        user = User.objects.create_user(
            email=normalized_email,
            full_name=full_name or normalized_email.split("@")[0].replace(".", " ").title(),
            company=company,
            portal_type=PortalType.CANDIDATE,
            phone=phone,
        )
        candidate_role = Role.objects.filter(company=company, name="Candidate").first()
        if candidate_role is not None:
            UserRole.objects.get_or_create(company=company, user=user, role=candidate_role)

    if user is None:
        return False, None

    # Invalidate prior unconsumed challenges for same user/scope
    now = timezone.now()
    EmailOTPChallenge.objects.filter(
        company=company,
        email=normalized_email,
        portal_scope=portal_scope,
        consumed_at__isnull=True,
    ).update(consumed_at=now)

    otp_code = _generate_6_digit_otp()
    challenge = EmailOTPChallenge.objects.create(
        company=company,
        email=normalized_email,
        portal_scope=portal_scope,
        otp_hash="",
        expires_at=now + timedelta(seconds=OTP_TTL_SECONDS),
    )
    challenge.otp_hash = hash_otp(otp_code, str(challenge.id))
    challenge.save(update_fields=["otp_hash"])

    dispatch_message(
        company=company,
        channel="email",
        recipient=normalized_email,
        subject=f"{company.name} Portal Verification Code",
        body=f"Your one-time verification code is {otp_code}. It expires in 10 minutes.",
        template_code="otp_login",
        idempotency_key=f"otp:{challenge.id}",
        metadata={"otp": otp_code, "portal_scope": portal_scope},
        is_sensitive_otp=True,
    )
    record_audit_event(
        company=company,
        actor_user=user,
        action=f"auth.{portal_scope}_otp_requested",
        module="auth",
        target_type="EmailOTPChallenge",
        target_id=str(challenge.id),
        request=request,
    )
    return True, challenge


@transaction.atomic
def verify_portal_otp(
    *,
    company: Company,
    email: str,
    portal_scope: str,
    otp_code: str,
    consent_accepted: bool = False,
    request=None,
) -> tuple[User | None, str]:
    """Verify hashed OTP in constant time with attempt locking and single-use consumption."""
    normalized_email = (email or "").strip().lower()
    now = timezone.now()

    challenge = (
        EmailOTPChallenge.objects.select_for_update()
        .filter(
            company=company,
            email=normalized_email,
            portal_scope=portal_scope,
            consumed_at__isnull=True,
        )
        .order_by("-created_at")
        .first()
    )
    if challenge is None:
        return None, "Invalid or expired verification code."

    if challenge.expires_at <= now:
        challenge.consumed_at = now
        challenge.save(update_fields=["consumed_at"])
        return None, "Verification code has expired. Please request a new one."

    if challenge.attempts >= challenge.max_attempts:
        challenge.consumed_at = now
        challenge.save(update_fields=["consumed_at"])
        return None, "Maximum OTP verification attempts exceeded. Request a new code."

    if not verify_otp_hash(otp_code.strip(), str(challenge.id), challenge.otp_hash):
        challenge.attempts += 1
        update_fields = ["attempts"]
        if challenge.attempts >= challenge.max_attempts:
            challenge.consumed_at = now
            update_fields.append("consumed_at")
        challenge.save(update_fields=update_fields)
        return None, "Invalid verification code."

    user = User.objects.filter(
        company=company,
        email=normalized_email,
        portal_type=portal_scope,
        is_active=True,
    ).first()
    if user is None:
        return None, "Account is inactive or unavailable."

    if portal_scope == PortalType.CANDIDATE:
        has_existing_consent = ConsentRecord.objects.filter(
            company=company,
            user=user,
            consent_type=ConsentRecord.ConsentType.DATA_USE,
            accepted=True,
        ).exists()
        if not has_existing_consent and not consent_accepted:
            return None, "DPDP data processing consent must be accepted to continue."
        if consent_accepted:
            ConsentRecord.objects.create(
                company=company,
                user=user,
                consent_type=ConsentRecord.ConsentType.DATA_USE,
                accepted=True,
                ip_address=request.META.get("REMOTE_ADDR") if request else None,
                user_agent=(request.META.get("HTTP_USER_AGENT", "")[:255] if request else ""),
            )

    challenge.consumed_at = now
    challenge.save(update_fields=["consumed_at"])

    record_audit_event(
        company=company,
        actor_user=user,
        action=f"auth.{portal_scope}_otp_verified",
        module="auth",
        target_type="User",
        target_id=str(user.id),
        request=request,
    )
    return user, ""
