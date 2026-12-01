"""M7 Offer Templates, Offers, Hashed Acceptance OTPs & Onboarding Document models."""

from __future__ import annotations

import json

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.crypto import decrypt_pii, encrypt_pii
from apps.core.models import TenantScopedMixin


class OfferTemplate(TenantScopedMixin):
    """Company-scoped HTML/text offer letter template supporting CTC & terms placeholders."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="offer_templates",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_offer_templates",
    )
    name = models.CharField(max_length=160)
    designation = models.CharField(max_length=160, blank=True)
    html_body = models.TextField()
    terms_and_conditions = models.TextField()
    default_probation_months = models.PositiveSmallIntegerField(default=6)
    is_default = models.BooleanField(default=False, db_index=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "offer_templates"
        ordering = ["-is_default", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "name"],
                name="uq_offer_tpl_company_name",
            )
        ]

    def clean(self) -> None:
        if (
            self.created_by_id
            and self.created_by.company_id is not None
            and self.created_by.company_id != self.company_id
        ):
            raise ValidationError("OfferTemplate creator must belong to the same company.")

    def __str__(self) -> str:
        return f"{self.name} ({self.company_id})"


class OfferStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    PENDING_APPROVAL = "pending_approval", "Pending HR Manager Approval"
    APPROVED = "approved", "Approved"
    SENT = "sent", "Sent to Candidate"
    ACCEPTED = "accepted", "Accepted"
    DECLINED = "declined", "Declined"
    EXPIRED = "expired", "Expired"


class OfferLetter(TenantScopedMixin):
    """Tenant-scoped candidate offer letter with encrypted CTC breakup, PDF, and OTP audit."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="offers",
    )
    application = models.ForeignKey(
        "jobs.Application",
        on_delete=models.CASCADE,
        related_name="offers",
    )
    candidate = models.ForeignKey(
        "candidates.Candidate",
        on_delete=models.CASCADE,
        related_name="offers",
    )
    job = models.ForeignKey(
        "jobs.Job",
        on_delete=models.CASCADE,
        related_name="offers",
    )
    template = models.ForeignKey(
        OfferTemplate,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="offers",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_offers",
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_offers",
    )
    status = models.CharField(
        max_length=24,
        choices=OfferStatus.choices,
        default=OfferStatus.DRAFT,
        db_index=True,
    )
    designation = models.CharField(max_length=160)
    work_location = models.CharField(max_length=160)
    joining_date = models.DateField()
    probation_months = models.PositiveSmallIntegerField(default=6)
    validity_days = models.PositiveSmallIntegerField(default=7)
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)

    annual_ctc_inr = models.PositiveBigIntegerField()
    ctc_breakup_encrypted = models.TextField(blank=True)
    terms_and_conditions = models.TextField()
    rendered_html = models.TextField(blank=True)

    pdf_file_path = models.CharField(max_length=500, blank=True)
    pdf_render_mode = models.CharField(max_length=24, default="mock")
    pdf_sha256 = models.CharField(max_length=64, blank=True)

    approved_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    day5_reminder_sent_at = models.DateTimeField(null=True, blank=True)
    responded_at = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    accepted_ip = models.GenericIPAddressField(null=True, blank=True)
    decline_reason = models.TextField(blank=True)

    class Meta:
        db_table = "offers"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company", "status", "created_at"], name="off_co_st_cr_idx"),
            models.Index(fields=["company", "expires_at"], name="off_co_exp_idx"),
        ]

    def set_ctc_breakup(self, breakup: dict[str, int]) -> None:
        normalized = {str(k): int(v) for k, v in breakup.items()}
        self.ctc_breakup_encrypted = encrypt_pii(json.dumps(normalized, sort_keys=True))

    def get_ctc_breakup(self) -> dict[str, int]:
        if not self.ctc_breakup_encrypted:
            return {}
        try:
            raw = decrypt_pii(self.ctc_breakup_encrypted)
            parsed = json.loads(raw)
            return {str(k): int(v) for k, v in parsed.items()}
        except Exception:  # noqa: BLE001
            return {}

    def clean(self) -> None:
        if self.application_id and self.application.company_id != self.company_id:
            raise ValidationError("Offer.application must belong to the same company.")
        if self.candidate_id and self.candidate.company_id != self.company_id:
            raise ValidationError("Offer.candidate must belong to the same company.")
        if self.job_id and self.job.company_id != self.company_id:
            raise ValidationError("Offer.job must belong to the same company.")
        if self.template_id and self.template.company_id != self.company_id:
            raise ValidationError("Offer.template must belong to the same company.")
        if self.annual_ctc_inr <= 0:
            raise ValidationError("Annual INR CTC must be greater than zero.")
        if self.validity_days < 1 or self.validity_days > 60:
            raise ValidationError("Offer validity_days must be between 1 and 60 days.")


class OfferOTPChallenge(TenantScopedMixin):
    """Hashed, single-use, expiring email OTP challenge for Offer Accept / Decline."""

    class IntendedAction(models.TextChoices):
        ACCEPT = "accept", "Accept Offer"
        DECLINE = "decline", "Decline Offer"

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="offer_otp_challenges",
    )
    offer = models.ForeignKey(
        OfferLetter,
        on_delete=models.CASCADE,
        related_name="otp_challenges",
    )
    candidate_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="offer_otp_challenges",
    )
    email = models.EmailField()
    action_intended = models.CharField(
        max_length=16,
        choices=IntendedAction.choices,
        default=IntendedAction.ACCEPT,
    )
    otp_hash = models.CharField(max_length=128)
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)
    attempt_count = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=5)

    class Meta:
        db_table = "offer_otp_challenges"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company", "offer", "consumed_at"], name="ootp_co_off_idx"),
        ]

    def clean(self) -> None:
        if self.offer_id and self.offer.company_id != self.company_id:
            raise ValidationError("OfferOTPChallenge.offer must belong to same company.")


class OnboardingDocType(models.TextChoices):
    ID_PROOF = "id_proof", "Government ID Proof"
    ADDRESS_PROOF = "address_proof", "Address Proof"
    EDUCATION_CERTIFICATE = "education_certificate", "Education Certificates"
    EXPERIENCE_RELIEVING = "experience_relieving", "Experience & Relieving Letters"
    LAST_PAYSLIPS = "last_payslips", "Last 3 Months Payslips"
    BANK_DETAILS = "bank_details", "Bank Account & Cancelled Cheque"
    PHOTO = "photo", "Passport Photograph"


ONBOARDING_DOC_ORDER: tuple[str, ...] = tuple(choice.value for choice in OnboardingDocType)


class OnboardingDocStatus(models.TextChoices):
    PENDING_UPLOAD = "pending_upload", "Pending Upload"
    UPLOADED = "uploaded", "Uploaded — Pending Verification"
    VERIFIED = "verified", "Verified by HR"
    REJECTED = "rejected", "Rejected — Re-upload Required"


class OnboardingDocument(TenantScopedMixin):
    """One checklist slot per required onboarding document with encrypted sensitive metadata."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="onboarding_documents",
    )
    application = models.ForeignKey(
        "jobs.Application",
        on_delete=models.CASCADE,
        related_name="onboarding_documents",
    )
    candidate = models.ForeignKey(
        "candidates.Candidate",
        on_delete=models.CASCADE,
        related_name="onboarding_documents",
    )
    offer = models.ForeignKey(
        OfferLetter,
        on_delete=models.CASCADE,
        related_name="onboarding_documents",
    )
    doc_type = models.CharField(
        max_length=32,
        choices=OnboardingDocType.choices,
        db_index=True,
    )
    file_path = models.CharField(max_length=500, blank=True)
    original_filename = models.CharField(max_length=255, blank=True)
    content_type = models.CharField(max_length=120, blank=True)
    size_bytes = models.PositiveIntegerField(default=0)
    sha256 = models.CharField(max_length=64, blank=True)
    storage_mode = models.CharField(max_length=20, default="mock")

    sensitive_metadata_encrypted = models.TextField(blank=True)
    masked_reference = models.CharField(max_length=120, blank=True)

    status = models.CharField(
        max_length=24,
        choices=OnboardingDocStatus.choices,
        default=OnboardingDocStatus.PENDING_UPLOAD,
        db_index=True,
    )
    verification_reason = models.TextField(blank=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="verified_onboarding_documents",
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    uploaded_at = models.DateTimeField(null=True, blank=True)
    reupload_count = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "onboarding_documents"
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "offer", "doc_type"],
                name="uq_onb_doc_offer_type",
            )
        ]

    def set_sensitive_reference(self, raw_reference: str) -> None:
        cleaned = (raw_reference or "").strip()
        if not cleaned:
            return
        self.sensitive_metadata_encrypted = encrypt_pii(cleaned)
        if len(cleaned) <= 4:
            self.masked_reference = "****"
        else:
            self.masked_reference = f"{'*' * max(4, len(cleaned) - 4)}{cleaned[-4:]}"

    def get_sensitive_reference(self) -> str:
        if not self.sensitive_metadata_encrypted:
            return ""
        try:
            return decrypt_pii(self.sensitive_metadata_encrypted)
        except Exception:  # noqa: BLE001
            return ""

    def clean(self) -> None:
        if self.application_id and self.application.company_id != self.company_id:
            raise ValidationError("OnboardingDocument.application must belong to same company.")
        if self.candidate_id and self.candidate.company_id != self.company_id:
            raise ValidationError("OnboardingDocument.candidate must belong to same company.")
        if self.offer_id and self.offer.company_id != self.company_id:
            raise ValidationError("OnboardingDocument.offer must belong to same company.")


class OnboardingRecord(TenantScopedMixin):
    """Per-application joining tracker, reminder ledger & not-joined fallback pointer."""

    class JoiningStatus(models.TextChoices):
        PENDING = "pending", "Pending Joining"
        REMINDER_SENT = "reminder_sent", "Joining Reminder Sent"
        JOINED = "joined", "Joined"
        NOT_JOINED = "not_joined", "Not Joined"

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="onboarding_records",
    )
    application = models.OneToOneField(
        "jobs.Application",
        on_delete=models.CASCADE,
        related_name="onboarding_record",
    )
    candidate = models.ForeignKey(
        "candidates.Candidate",
        on_delete=models.CASCADE,
        related_name="onboarding_records",
    )
    offer = models.OneToOneField(
        OfferLetter,
        on_delete=models.CASCADE,
        related_name="onboarding_record",
    )
    expected_joining_date = models.DateField()
    joining_status = models.CharField(
        max_length=24,
        choices=JoiningStatus.choices,
        default=JoiningStatus.PENDING,
        db_index=True,
    )
    reminder_count = models.PositiveSmallIntegerField(default=0)
    last_reminder_at = models.DateTimeField(null=True, blank=True)
    joined_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="confirmed_onboarding_records",
    )
    next_best_candidate_id = models.UUIDField(null=True, blank=True)

    class Meta:
        db_table = "onboarding_records"
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["company", "joining_status", "expected_joining_date"],
                name="onb_co_st_jd_idx",
            )
        ]

    def clean(self) -> None:
        if self.application_id and self.application.company_id != self.company_id:
            raise ValidationError("OnboardingRecord.application must belong to same company.")
        if self.offer_id and self.offer.company_id != self.company_id:
            raise ValidationError("OnboardingRecord.offer must belong to same company.")
