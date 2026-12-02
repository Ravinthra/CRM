"""Tenant-scoped custom User model, Passkeys (WebAuthn), TOTP, Setup Codes, and DPDP Consent."""

from __future__ import annotations

import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.crypto import decrypt_pii, encrypt_pii, mask_phone, normalize_indian_phone
from apps.core.models import TimeStampedModel


class PortalType(models.TextChoices):
    STAFF = "staff", "Staff CRM"
    CLIENT = "client", "Client Portal"
    CANDIDATE = "candidate", "Candidate Portal"
    SUPER_ADMIN = "super_admin", "Platform Super Admin"


def build_internal_username(
    company_id: uuid.UUID | str | None,
    portal_type: str,
    email: str,
) -> str:
    tenant_part = str(company_id) if company_id else "platform"
    return f"{tenant_part}:{portal_type}:{email.strip().lower()}"[:255]


class UserManager(BaseUserManager):
    """Custom manager preserving tenant + portal isolation on user creation."""

    use_in_migrations = True

    def _create_user(
        self,
        email: str,
        full_name: str,
        password: str | None = None,
        *,
        company=None,
        portal_type: str = PortalType.STAFF,
        **extra_fields,
    ):
        if not email:
            raise ValueError("Email address is required.")
        normalized_email = self.normalize_email(email).lower()
        company_id = company.id if company is not None else extra_fields.get("company_id")
        if portal_type != PortalType.SUPER_ADMIN and company_id is None:
            raise ValueError("Non-super-admin users must belong to a company.")

        raw_phone = extra_fields.pop("phone", "")
        phone_encrypted = extra_fields.pop("phone_encrypted", "")
        phone_last4 = extra_fields.pop("phone_last4", "")
        if raw_phone:
            norm_phone = normalize_indian_phone(raw_phone)
            phone_encrypted = encrypt_pii(norm_phone)
            phone_last4 = norm_phone[-4:]

        username = extra_fields.pop(
            "username",
            build_internal_username(company_id, portal_type, normalized_email),
        )
        user = self.model(
            username=username,
            email=normalized_email,
            full_name=full_name.strip(),
            company=company,
            portal_type=portal_type,
            phone_encrypted=phone_encrypted,
            phone_last4=phone_last4,
            **extra_fields,
        )
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.full_clean(exclude=["password"])
        user.save(using=self._db)
        return user

    def create_user(self, email: str, full_name: str, password: str | None = None, **extra_fields):
        return self._create_user(email, full_name, password, **extra_fields)

    def create_superuser(self, email: str, full_name: str, password: str, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("portal_type", PortalType.SUPER_ADMIN)
        return self._create_user(email, full_name, password, company=None, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """Unified user table with strict company_id & portal_type isolation."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    username = models.CharField(max_length=255, unique=True)
    email = models.EmailField(db_index=True)
    full_name = models.CharField(max_length=160)
    portal_type = models.CharField(
        max_length=20,
        choices=PortalType.choices,
        default=PortalType.STAFF,
        db_index=True,
    )
    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="users",
        null=True,
        blank=True,
    )
    department = models.CharField(max_length=100, blank=True)
    reports_to = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="direct_reports",
    )
    phone_encrypted = models.TextField(blank=True)
    phone_last4 = models.CharField(max_length=4, blank=True)
    totp_secret_encrypted = models.TextField(blank=True)
    totp_enabled = models.BooleanField(default=False)
    totp_confirmed_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = "username"
    REQUIRED_FIELDS = ["email", "full_name"]

    class Meta:
        db_table = "users"
        ordering = ["full_name", "email"]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "email", "portal_type"],
                name="uq_user_company_email_portal",
            ),
        ]
        indexes = [
            models.Index(fields=["company", "portal_type", "is_active"]),
        ]

    def clean(self) -> None:
        if self.portal_type != PortalType.SUPER_ADMIN and self.company_id is None:
            raise ValidationError("Staff, Client, and Candidate users must belong to a company.")
        if self.portal_type == PortalType.SUPER_ADMIN and self.company_id is not None:
            raise ValidationError("Platform Super Admin must remain distinct from tenant Admins.")
        if self.reports_to_id and self.reports_to.company_id != self.company_id:
            raise ValidationError("reports_to manager must belong to the same company.")
        self.email = (self.email or "").strip().lower()
        self.username = build_internal_username(self.company_id, self.portal_type, self.email)

    def set_phone(self, raw_phone: str) -> None:
        normalized = normalize_indian_phone(raw_phone)
        self.phone_encrypted = encrypt_pii(normalized)
        self.phone_last4 = normalized[-4:]

    def get_phone_decrypted(self) -> str:
        return decrypt_pii(self.phone_encrypted) if self.phone_encrypted else ""

    def get_phone_masked(self) -> str:
        if not self.phone_last4:
            return ""
        return mask_phone(f"+91000000{self.phone_last4}")

    def __str__(self) -> str:
        return f"{self.full_name} <{self.email}> [{self.portal_type}]"


class PasskeyCredential(TimeStampedModel):
    """WebAuthn passkey credentials per user (table `passkeys` per Brief Sec 7 M1)."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="passkeys",
        null=True,
        blank=True,
    )
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="passkeys",
    )
    credential_id = models.TextField()
    credential_id_hash = models.CharField(max_length=64, unique=True)
    public_key = models.TextField()
    sign_count = models.PositiveIntegerField(default=0)
    transports_json = models.JSONField(default=list, blank=True)
    device_label = models.CharField(max_length=160, blank=True)
    aaguid = models.CharField(max_length=64, blank=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "passkeys"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "is_active"]),
        ]

    def clean(self) -> None:
        if self.user_id and self.user.company_id != self.company_id:
            raise ValidationError("Passkey company must match user company.")


class SetupCodeChallenge(TimeStampedModel):
    """Direct-handover 24-hour one-time setup codes for Staff & Client onboarding/recovery.

    Never transmitted via email, SMS, or WhatsApp; shown directly to Admin/Recruiter.
    """

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="setup_codes",
        null=True,
        blank=True,
    )
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="setup_codes",
    )
    issued_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="issued_setup_codes",
    )
    portal_scope = models.CharField(max_length=20, choices=PortalType.choices)
    code_hash = models.CharField(max_length=64)
    expires_at = models.DateTimeField(db_index=True)
    attempts = models.PositiveIntegerField(default=0)
    max_attempts = models.PositiveIntegerField(default=5)
    consumed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "setup_codes"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "expires_at"]),
        ]


class WebAuthnChallenge(TimeStampedModel):
    """Short-lived single-use WebAuthn challenge for registration, login, and offer acceptance."""

    class Purpose(models.TextChoices):
        REGISTER = "register", "Passkey Registration"
        LOGIN = "login", "Passkey Login"
        OFFER_ACCEPT = "offer_accept", "Offer Acceptance"

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="webauthn_challenges",
        null=True,
        blank=True,
    )
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="webauthn_challenges",
        null=True,
        blank=True,
    )
    purpose = models.CharField(max_length=32, choices=Purpose.choices)
    portal_scope = models.CharField(max_length=20, blank=True)
    target_id = models.CharField(max_length=64, blank=True)
    challenge_b64 = models.CharField(max_length=255, db_index=True)
    expires_at = models.DateTimeField(db_index=True)
    consumed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "webauthn_challenges"
        ordering = ["-created_at"]


class ConsentRecord(TimeStampedModel):
    """DPDP Act 2023 explicit consent records per tenant and user."""

    class ConsentType(models.TextChoices):
        DATA_USE = "data_use", "Personal Data Processing"
        RECORDING = "recording", "Interview Recording"
        PROCTORING = "proctoring", "Aptitude Proctoring"

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="consent_records",
    )
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="consents",
    )
    consent_type = models.CharField(max_length=30, choices=ConsentType.choices)
    accepted = models.BooleanField(default=True)
    policy_version = models.CharField(max_length=40, default="dpdp-2023-v1")
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = "consent_records"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company", "user", "consent_type"]),
        ]

    def clean(self) -> None:
        if self.user_id and self.user.company_id != self.company_id:
            raise ValidationError("Consent user must belong to the same company.")
