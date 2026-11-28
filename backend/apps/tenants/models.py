"""Tenant-scoped platform models: Company, Settings, Templates, Notifications, AuditLog."""

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import TimeStampedModel


def default_screening_weights() -> dict[str, int]:
    return {
        "skills": 40,
        "experience": 25,
        "projects": 15,
        "qualification": 10,
        "other_requirements": 10,
    }


class Company(TimeStampedModel):
    """Multi-tenant organization (agency or employer) owning all downstream records."""

    class CompanyType(models.TextChoices):
        AGENCY = "agency", "Staffing Agency"
        EMPLOYER = "employer", "Direct Employer"

    class SubscriptionPlan(models.TextChoices):
        STARTER = "starter", "Starter"
        GROWTH = "growth", "Growth"
        ENTERPRISE = "enterprise", "Enterprise"

    class SubscriptionStatus(models.TextChoices):
        TRIAL = "trial", "Trial"
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
        CANCELLED = "cancelled", "Cancelled"

    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=100, unique=True)
    company_type = models.CharField(
        max_length=20,
        choices=CompanyType.choices,
        default=CompanyType.AGENCY,
    )
    subscription_plan = models.CharField(
        max_length=30,
        choices=SubscriptionPlan.choices,
        default=SubscriptionPlan.STARTER,
    )
    subscription_status = models.CharField(
        max_length=30,
        choices=SubscriptionStatus.choices,
        default=SubscriptionStatus.TRIAL,
    )
    marketplace_subscription_id = models.CharField(
        max_length=120,
        null=True,
        blank=True,
        unique=True,
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "companies"
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.slug})"


class CompanySettings(TimeStampedModel):
    """Per-company configurable defaults matching Brief Section 6 strict rules."""

    class ProctoringStrikeAction(models.TextChoices):
        FREEZE = "freeze", "Freeze & Recruiter Review"
        TERMINATE = "terminate", "Terminate Immediately"

    company = models.OneToOneField(
        Company,
        on_delete=models.CASCADE,
        related_name="settings",
    )
    timezone = models.CharField(max_length=64, default="Asia/Kolkata")
    blind_screening_default = models.BooleanField(default=False)
    recording_retention_days = models.PositiveIntegerField(default=90)
    offer_validity_days = models.PositiveIntegerField(default=7)
    proctoring_strike_action = models.CharField(
        max_length=20,
        choices=ProctoringStrikeAction.choices,
        default=ProctoringStrikeAction.FREEZE,
    )
    screening_weights_json = models.JSONField(default=default_screening_weights)

    class Meta:
        db_table = "company_settings"

    def clean(self) -> None:
        weights = self.screening_weights_json or {}
        required_keys = {
            "skills",
            "experience",
            "projects",
            "qualification",
            "other_requirements",
        }
        if set(weights.keys()) != required_keys:
            raise ValidationError(
                "screening_weights_json must contain skills, experience, projects, "
                "qualification, and other_requirements."
            )
        total = sum(int(v) for v in weights.values())
        if total != 100 or any(int(v) < 0 for v in weights.values()):
            raise ValidationError("Screening weights must be non-negative and sum to 100.")


class MessageTemplate(TimeStampedModel):
    """Tenant-scoped email, SMS, and WhatsApp notification templates (EN/TA/HI)."""

    class Channel(models.TextChoices):
        EMAIL = "email", "Email"
        SMS = "sms", "SMS (MSG91)"
        WHATSAPP = "whatsapp", "WhatsApp Cloud API"

    class Language(models.TextChoices):
        ENGLISH = "en", "English"
        TAMIL = "ta", "Tamil"
        HINDI = "hi", "Hindi"

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="templates",
    )
    channel = models.CharField(max_length=20, choices=Channel.choices)
    code = models.CharField(max_length=80)
    name = models.CharField(max_length=160)
    language = models.CharField(
        max_length=10,
        choices=Language.choices,
        default=Language.ENGLISH,
    )
    subject = models.CharField(max_length=255, blank=True)
    body = models.TextField()
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "templates"
        ordering = ["channel", "code", "language"]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "channel", "code", "language"],
                name="uq_template_company_channel_code_lang",
            )
        ]


class Notification(TimeStampedModel):
    """Tenant-scoped in-app notifications & bell feed."""

    class Channel(models.TextChoices):
        IN_APP = "in_app", "In-App"
        EMAIL = "email", "Email"
        SMS = "sms", "SMS"
        WHATSAPP = "whatsapp", "WhatsApp"

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    recipient_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
        null=True,
        blank=True,
    )
    portal_scope = models.CharField(max_length=20, default="staff")
    title = models.CharField(max_length=200)
    message = models.TextField()
    channel = models.CharField(max_length=20, choices=Channel.choices, default=Channel.IN_APP)
    is_read = models.BooleanField(default=False, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "notifications"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company", "recipient_user", "is_read"]),
        ]

    def clean(self) -> None:
        if (
            self.recipient_user_id
            and self.recipient_user.company_id is not None
            and self.recipient_user.company_id != self.company_id
        ):
            raise ValidationError("Cross-tenant notification recipient is forbidden.")


class AuditLog(TimeStampedModel):
    """Immutable audit trail for logins, role edits, overrides, exports, and decisions."""

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="audit_logs",
        null=True,
        blank=True,
    )
    actor_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_events",
    )
    actor_email = models.EmailField(blank=True)
    actor_role = models.CharField(max_length=60, blank=True)
    portal_scope = models.CharField(max_length=30, blank=True)
    action = models.CharField(max_length=100, db_index=True)
    module = models.CharField(max_length=60, db_index=True)
    target_type = models.CharField(max_length=80, blank=True)
    target_id = models.CharField(max_length=80, blank=True)
    reason = models.TextField(blank=True)
    metadata_json = models.JSONField(default=dict)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = "audit_logs"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company", "created_at"]),
            models.Index(fields=["company", "module", "action"]),
        ]


class MessageDispatchLog(TimeStampedModel):
    """Redacted delivery log for email/SMS/WhatsApp adapter dispatches (never stores OTPs)."""

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="message_dispatches",
    )
    channel = models.CharField(max_length=20)
    recipient_masked = models.CharField(max_length=160)
    template_code = models.CharField(max_length=80, blank=True)
    mode = models.CharField(max_length=20)
    status = models.CharField(max_length=30)
    idempotency_key = models.CharField(max_length=120, unique=True)
    error_message = models.TextField(blank=True)

    class Meta:
        db_table = "message_dispatch_logs"
        ordering = ["-created_at"]


class MarketplaceWebhookEvent(TimeStampedModel):
    """Microsoft Marketplace webhook ingestion log with signature & idempotency tracking."""

    company = models.ForeignKey(
        Company,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="marketplace_events",
    )
    delivery_id = models.CharField(max_length=120, unique=True)
    event_type = models.CharField(max_length=80)
    signature_verified = models.BooleanField(default=False)
    payload_json = models.JSONField(default=dict)
    status = models.CharField(max_length=30, default="received")
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "marketplace_webhook_events"
        ordering = ["-created_at"]


class TenantExportArtifact(TimeStampedModel):
    """Tracks background tenant-scoped exports so files never cross company boundaries."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="export_artifacts",
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="requested_exports",
    )
    export_type = models.CharField(max_length=60, default="audit_logs_csv")
    file_rel_path = models.CharField(max_length=255, blank=True)
    row_count = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    error_message = models.TextField(blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "tenant_export_artifacts"
        ordering = ["-created_at"]

    def clean(self) -> None:
        if (
            self.requested_by_id
            and self.requested_by.company_id is not None
            and self.requested_by.company_id != self.company_id
        ):
            raise ValidationError("Cross-tenant export requester is forbidden.")
        if self.file_rel_path and not self.file_rel_path.startswith(f"{self.company_id}/"):
            raise ValidationError("Export artifact path must be prefixed by company_id.")
