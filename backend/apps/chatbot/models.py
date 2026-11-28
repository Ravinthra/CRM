"""Tenant-scoped Chatbot sessions, multi-language messages, and idempotent WhatsApp webhooks."""

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import TenantScopedMixin


class ChatbotChannel(models.TextChoices):
    WEB = "web", "Website Career / Portal"
    WHATSAPP = "whatsapp", "WhatsApp Cloud API"


class ChatbotLanguage(models.TextChoices):
    ENGLISH = "en", "English"
    TAMIL = "ta", "Tamil"
    HINDI = "hi", "Hindi"


class ChatbotState(models.TextChoices):
    GREETING = "greeting", "Greeting"
    COLLECT_IDENTITY = "collect_identity", "Identity & Consent"
    COLLECT_EDUCATION = "collect_education", "Education"
    COLLECT_EXPERIENCE = "collect_experience", "Experience"
    COLLECT_ROLE = "collect_role", "Target Role"
    COLLECT_SKILLS = "collect_skills", "Skills"
    COLLECT_PROJECTS = "collect_projects", "Projects"
    COLLECT_EXPECTED_SALARY = "collect_expected_salary", "Expected Salary (INR)"
    COLLECT_NOTICE_PERIOD = "collect_notice_period", "Notice Period"
    COLLECT_AVAILABILITY = "collect_availability", "Availability"
    COLLECT_CV = "collect_cv", "CV Upload"
    COMPLETED = "completed", "Completed"
    HANDOFF = "handoff", "Recruiter Handoff"


class ChatbotSession(TenantScopedMixin):
    """Stateful candidate chatbot conversation isolated per company_id."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="chatbot_sessions",
    )
    job = models.ForeignKey(
        "jobs.Job",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="chatbot_sessions",
    )
    candidate = models.ForeignKey(
        "candidates.Candidate",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="chatbot_sessions",
    )
    application = models.ForeignKey(
        "jobs.Application",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="chatbot_sessions",
    )
    channel = models.CharField(
        max_length=20,
        choices=ChatbotChannel.choices,
        default=ChatbotChannel.WEB,
        db_index=True,
    )
    language = models.CharField(
        max_length=10,
        choices=ChatbotLanguage.choices,
        default=ChatbotLanguage.ENGLISH,
    )
    external_user_ref = models.CharField(max_length=160, blank=True, db_index=True)
    identity_verified = models.BooleanField(default=False)
    state = models.CharField(
        max_length=32,
        choices=ChatbotState.choices,
        default=ChatbotState.GREETING,
        db_index=True,
    )
    collected_data_json = models.JSONField(default=dict, blank=True)
    preferred_slot_note = models.CharField(max_length=200, blank=True)
    handoff_requested = models.BooleanField(default=False, db_index=True)
    handoff_reason = models.TextField(blank=True)
    handoff_assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_chatbot_handoffs",
    )
    handoff_resolved = models.BooleanField(default=False)

    class Meta:
        db_table = "chatbot_sessions"
        ordering = ["-updated_at"]
        indexes = [
            models.Index(
                fields=["company", "channel", "external_user_ref"],
                name="chat_co_chan_ext_idx",
            ),
        ]

    def clean(self) -> None:
        if self.job_id and self.job.company_id != self.company_id:
            raise ValidationError("ChatbotSession.company_id must match Job.company_id.")
        if self.candidate_id and self.candidate.company_id != self.company_id:
            raise ValidationError("ChatbotSession.company_id must match Candidate.company_id.")
        if self.application_id and self.application.company_id != self.company_id:
            raise ValidationError("ChatbotSession.company_id must match Application.company_id.")


class ChatbotMessage(TenantScopedMixin):
    """Turn-by-turn message ledger inside a ChatbotSession."""

    class Sender(models.TextChoices):
        CANDIDATE = "candidate", "Candidate"
        BOT = "bot", "Chatbot"
        RECRUITER = "recruiter", "Recruiter"

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="chatbot_messages",
    )
    session = models.ForeignKey(
        ChatbotSession,
        on_delete=models.CASCADE,
        related_name="messages",
    )
    sender = models.CharField(max_length=20, choices=Sender.choices)
    language = models.CharField(
        max_length=10,
        choices=ChatbotLanguage.choices,
        default=ChatbotLanguage.ENGLISH,
    )
    intent = models.CharField(max_length=40, blank=True)
    text = models.TextField()
    external_message_id = models.CharField(max_length=160, blank=True, db_index=True)
    metadata_json = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "chatbot_messages"
        ordering = ["created_at"]

    def clean(self) -> None:
        if self.session_id and self.session.company_id != self.company_id:
            raise ValidationError("ChatbotMessage.company_id must match ChatbotSession.company_id.")


class WhatsAppWebhookEvent(TenantScopedMixin):
    """Idempotency & signature audit ledger for WhatsApp Business Cloud API webhooks."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="whatsapp_webhook_events",
    )
    external_message_id = models.CharField(max_length=160)
    from_phone = models.CharField(max_length=32, blank=True)
    payload_sha256 = models.CharField(max_length=64)
    signature_valid = models.BooleanField(default=True)
    processing_status = models.CharField(max_length=30, default="processed")
    response_payload_json = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "whatsapp_webhook_events"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "external_message_id"],
                name="uq_wa_webhook_company_msg",
            ),
        ]
