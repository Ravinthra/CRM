"""M5 Interview Scheduling, Interviewer Availability, Recordings, Transcripts, and Scorecards."""

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import TenantScopedMixin


class CalendarProvider(models.TextChoices):
    INTERNAL = "internal", "Internal CRM Calendar"
    MICROSOFT_OUTLOOK = "microsoft_outlook", "Microsoft Outlook (Graph API)"
    GOOGLE_CALENDAR = "google_calendar", "Google Calendar"


class InterviewMode(models.TextChoices):
    AI_VOICE_VIDEO = "ai_voice_video", "AI Voice / Video Room"
    LIVE_VIDEO = "live_video", "Live Video Meeting (Teams / Meet)"


class InterviewStatus(models.TextChoices):
    PENDING_SLOT = "pending_slot", "Awaiting Candidate Slot"
    SCHEDULED = "scheduled", "Scheduled"
    RESCHEDULED = "rescheduled", "Rescheduled"
    IN_PROGRESS = "in_progress", "In Progress"
    COMPLETED = "completed", "Completed"
    NO_SHOW_RETRY = "no_show_retry", "No-show Retry Invited"
    NO_SHOW = "no_show", "No-show"
    CANCELLED = "cancelled", "Cancelled"


class InterviewerAvailability(TenantScopedMixin):
    """Published interviewer availability slot eligible for candidate self-booking."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="interviewer_slots",
    )
    interviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="availability_slots",
    )
    job = models.ForeignKey(
        "jobs.Job",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="interview_slots",
    )
    start_at = models.DateTimeField(db_index=True)
    end_at = models.DateTimeField()
    timezone = models.CharField(max_length=64, default="Asia/Kolkata")
    calendar_provider = models.CharField(
        max_length=32,
        choices=CalendarProvider.choices,
        default=CalendarProvider.MICROSOFT_OUTLOOK,
    )
    is_booked = models.BooleanField(default=False, db_index=True)
    external_calendar_event_id = models.CharField(max_length=180, blank=True)

    class Meta:
        db_table = "interviewer_availability"
        ordering = ["start_at"]
        indexes = [
            models.Index(fields=["company", "is_booked", "start_at"], name="slot_comp_book_st_idx"),
        ]

    def clean(self) -> None:
        if (
            self.interviewer_id
            and self.interviewer.company_id is not None
            and self.interviewer.company_id != self.company_id
        ):
            raise ValidationError("Interviewer must belong to the same company.")
        if self.job_id and self.job.company_id != self.company_id:
            raise ValidationError("Availability job must belong to the same company.")
        if self.end_at and self.start_at and self.end_at <= self.start_at:
            raise ValidationError("Availability slot end_at must be strictly after start_at.")

    def __str__(self) -> str:
        return f"Slot {self.interviewer_id} ({self.start_at.isoformat()})"


class Interview(TenantScopedMixin):
    """Scheduled Round 1 AI / interviewer session bound strictly to one company_id."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="interviews",
    )
    application = models.ForeignKey(
        "jobs.Application",
        on_delete=models.CASCADE,
        related_name="interviews",
    )
    job = models.ForeignKey(
        "jobs.Job",
        on_delete=models.CASCADE,
        related_name="interviews",
    )
    candidate = models.ForeignKey(
        "candidates.Candidate",
        on_delete=models.CASCADE,
        related_name="interviews",
    )
    scheduled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="scheduled_interviews",
    )
    interviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_interviews",
    )
    slot = models.ForeignKey(
        InterviewerAvailability,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="booked_interviews",
    )

    round_number = models.PositiveSmallIntegerField(default=1)
    round_type = models.CharField(max_length=32, default="ai_round_1")
    title = models.CharField(max_length=200)
    mode = models.CharField(
        max_length=24,
        choices=InterviewMode.choices,
        default=InterviewMode.AI_VOICE_VIDEO,
    )
    status = models.CharField(
        max_length=24,
        choices=InterviewStatus.choices,
        default=InterviewStatus.PENDING_SLOT,
        db_index=True,
    )

    # Round 1 defaults (Brief Section 6.3: 8-12 questions, 20-30 minutes)
    question_count = models.PositiveSmallIntegerField(default=8)
    duration_minutes = models.PositiveSmallIntegerField(default=25)
    scheduled_start_at = models.DateTimeField(null=True, blank=True, db_index=True)
    scheduled_end_at = models.DateTimeField(null=True, blank=True)

    # Calendar & Meeting integration metadata
    calendar_provider = models.CharField(
        max_length=32,
        choices=CalendarProvider.choices,
        default=CalendarProvider.MICROSOFT_OUTLOOK,
    )
    calendar_sync_mode = models.CharField(max_length=20, default="mock")
    external_calendar_event_id = models.CharField(max_length=180, blank=True)
    meeting_link = models.CharField(max_length=500, blank=True)

    # Brief Section 6.3 Reschedule (max 1) & No-show (reminder + 1 retry, then No-show)
    reschedule_count = models.PositiveSmallIntegerField(default=0)
    no_show_count = models.PositiveSmallIntegerField(default=0)
    last_no_show_at = models.DateTimeField(null=True, blank=True)

    # Explicit DPDP consent before recording ("I agree") & withdrawal safeguard
    recording_consent_accepted = models.BooleanField(default=False)
    recording_consent_at = models.DateTimeField(null=True, blank=True)
    recording_withdrawn_at = models.DateTimeField(null=True, blank=True)

    questions_json = models.JSONField(default=list, blank=True)
    current_question_index = models.PositiveSmallIntegerField(default=0)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    passed = models.BooleanField(default=False, db_index=True)

    class Meta:
        db_table = "interviews"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company", "status", "scheduled_start_at"], name="int_comp_stat_start_idx"),  # noqa: E501
            models.Index(fields=["company", "interviewer"], name="int_comp_interviewer_idx"),
        ]

    def clean(self) -> None:
        if self.application_id and self.application.company_id != self.company_id:
            raise ValidationError("Interview application must belong to the same company.")
        if self.job_id and self.job.company_id != self.company_id:
            raise ValidationError("Interview job must belong to the same company.")
        if self.candidate_id and self.candidate.company_id != self.company_id:
            raise ValidationError("Interview candidate must belong to the same company.")
        if self.interviewer_id and self.interviewer.company_id != self.company_id:
            raise ValidationError("Assigned interviewer must belong to the same company.")
        if self.scheduled_by_id and self.scheduled_by.company_id != self.company_id:
            raise ValidationError("Interview scheduler must belong to the same company.")
        if self.slot_id and self.slot.company_id != self.company_id:
            raise ValidationError("Interview slot must belong to the same company.")
        if self.round_type == "ai_round_1":
            if not (8 <= self.question_count <= 12):
                raise ValidationError("Round 1 AI interview must configure 8 to 12 questions.")
            if not (20 <= self.duration_minutes <= 30):
                raise ValidationError("Round 1 AI interview duration must be 20 to 30 minutes.")

    def __str__(self) -> str:
        return f"{self.title} ({self.status})"


class InterviewRecording(TenantScopedMixin):
    """Private consented audio/video recording metadata for an interview."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="interview_recordings",
    )
    interview = models.ForeignKey(
        Interview,
        on_delete=models.CASCADE,
        related_name="recordings",
    )
    file_path = models.CharField(max_length=500)
    content_type = models.CharField(max_length=120, default="audio/webm")
    size_bytes = models.PositiveIntegerField(default=0)
    duration_seconds = models.PositiveIntegerField(default=0)
    storage_mode = models.CharField(max_length=20, default="mock")
    consent_verified = models.BooleanField(default=True)

    class Meta:
        db_table = "interview_recordings"
        ordering = ["-created_at"]

    def clean(self) -> None:
        if self.interview_id and self.interview.company_id != self.company_id:
            raise ValidationError("Recording interview must belong to same company.")


class InterviewTranscript(TenantScopedMixin):
    """Structured Q&A and Azure Speech caption transcript stored with the interview."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="interview_transcripts",
    )
    interview = models.OneToOneField(
        Interview,
        on_delete=models.CASCADE,
        related_name="transcript",
    )
    turns_json = models.JSONField(default=list, blank=True)
    full_transcript_text = models.TextField(blank=True)
    speech_adapter_mode = models.CharField(max_length=20, default="mock")
    language = models.CharField(max_length=12, default="en")

    class Meta:
        db_table = "interview_transcripts"
        ordering = ["-created_at"]


class InterviewScorecard(TenantScopedMixin):
    """Weighted Round 1 scorecard (35/25/20/10/10, 60%+ pass) backed by Shared AI Gateway."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="interview_scorecards",
    )
    interview = models.OneToOneField(
        Interview,
        on_delete=models.CASCADE,
        related_name="scorecard",
    )
    technical_score = models.FloatField(default=0.0)
    problem_solving_score = models.FloatField(default=0.0)
    practical_score = models.FloatField(default=0.0)
    communication_score = models.FloatField(default=0.0)
    confidence_score = models.FloatField(default=0.0)
    weighted_total_score = models.FloatField(default=0.0)
    passed = models.BooleanField(default=False, db_index=True)

    strengths_json = models.JSONField(default=list, blank=True)
    weak_areas_json = models.JSONField(default=list, blank=True)
    evidence_json = models.JSONField(default=list, blank=True)
    summary_reason = models.TextField()
    model_version = models.CharField(max_length=100)
    ai_evaluation = models.ForeignKey(
        "ai_gateway.AIEvaluation",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="interview_scorecards",
    )
    human_reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_interview_scorecards",
    )
    human_notes = models.TextField(blank=True)
    human_reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "interview_scorecards"
        ordering = ["-created_at"]
