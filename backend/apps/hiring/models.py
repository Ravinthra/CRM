"""M7 Client Portal, Candidate Sharing, Hire Confidence Reports & HR Decision models."""

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import TenantScopedMixin


class ClientOrganization(TenantScopedMixin):
    """Agency client account belonging strictly to one staffing/recruitment tenant."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="clients",
    )
    name = models.CharField(max_length=160)
    contact_email = models.EmailField(blank=True)
    industry = models.CharField(max_length=100, blank=True)
    allow_recording_access = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "clients"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["company", "name"], name="uq_client_company_name"),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.company_id})"


class ClientUser(TenantScopedMixin):
    """Links a PortalType.CLIENT User account to a specific ClientOrganization."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="client_users",
    )
    client = models.ForeignKey(
        ClientOrganization,
        on_delete=models.CASCADE,
        related_name="client_users",
    )
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="client_membership",
    )
    title = models.CharField(max_length=120, blank=True)

    class Meta:
        db_table = "client_users"
        ordering = ["created_at"]

    def clean(self) -> None:
        if self.client_id and self.client.company_id != self.company_id:
            raise ValidationError("ClientUser.client must belong to the same company.")
        if (
            self.user_id
            and self.user.company_id is not None
            and self.user.company_id != self.company_id
        ):
            raise ValidationError("ClientUser.user must belong to the same company.")


class ClientJobRequest(TenantScopedMixin):
    """Job requisition request raised from Client Portal and converted into Job by Recruiter."""

    class RequestStatus(models.TextChoices):
        SUBMITTED = "submitted", "Submitted"
        CONVERTED = "converted", "Converted to Job"
        DECLINED = "declined", "Declined"

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="client_job_requests",
    )
    client = models.ForeignKey(
        ClientOrganization,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="job_requests",
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="raised_job_requests",
    )
    title = models.CharField(max_length=200)
    department = models.CharField(max_length=100, default="Engineering")
    description = models.TextField()
    skills_json = models.JSONField(default=list, blank=True)
    min_experience_years = models.PositiveSmallIntegerField(default=1)
    max_experience_years = models.PositiveSmallIntegerField(default=5)
    salary_min_inr = models.PositiveBigIntegerField(default=600000)
    salary_max_inr = models.PositiveBigIntegerField(default=1800000)
    location = models.CharField(max_length=160, default="Bengaluru, India")
    openings_count = models.PositiveIntegerField(default=1)
    status = models.CharField(
        max_length=24,
        choices=RequestStatus.choices,
        default=RequestStatus.SUBMITTED,
        db_index=True,
    )
    converted_job = models.ForeignKey(
        "jobs.Job",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="source_client_requests",
    )
    converted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="converted_client_requests",
    )
    converted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "client_job_requests"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company", "status", "created_at"], name="cjr_co_st_cr_idx"),
        ]

    def clean(self) -> None:
        if self.client_id and self.client.company_id != self.company_id:
            raise ValidationError("ClientJobRequest.client must belong to the same company.")
        if (
            self.requested_by_id
            and self.requested_by.company_id is not None
            and self.requested_by.company_id != self.company_id
        ):
            raise ValidationError("Requester must belong to the same company.")
        if self.converted_job_id and self.converted_job.company_id != self.company_id:
            raise ValidationError("Converted job must belong to the same company.")


class SharedCandidateRecord(TenantScopedMixin):
    """Explicit recruiter-curated shortlist record granting Client visibility."""

    class ShareStatus(models.TextChoices):
        SHARED = "shared", "Shared for Review"
        SHORTLISTED = "shortlisted", "Client Shortlisted"
        APPROVED = "approved", "Client Approved for Interview"
        REJECTED = "rejected", "Client Rejected"

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="shared_candidates",
    )
    application = models.ForeignKey(
        "jobs.Application",
        on_delete=models.CASCADE,
        related_name="client_shares",
    )
    candidate = models.ForeignKey(
        "candidates.Candidate",
        on_delete=models.CASCADE,
        related_name="client_shares",
    )
    job = models.ForeignKey(
        "jobs.Job",
        on_delete=models.CASCADE,
        related_name="shared_candidates",
    )
    client = models.ForeignKey(
        ClientOrganization,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="shared_candidates",
    )
    shared_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="shared_candidate_records",
    )
    shared_with_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="received_candidate_shares",
    )
    share_note = models.TextField(blank=True)
    allow_recording_access = models.BooleanField(default=False)
    status = models.CharField(
        max_length=24,
        choices=ShareStatus.choices,
        default=ShareStatus.SHARED,
        db_index=True,
    )
    decision_comment = models.TextField(blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="decided_client_shares",
    )
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "shared_candidates"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company", "status", "created_at"], name="shc_co_st_cr_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "application", "client"],
                name="uq_shared_app_client",
            )
        ]

    def clean(self) -> None:
        if self.application_id and self.application.company_id != self.company_id:
            raise ValidationError("Shared application must belong to the same company.")
        if self.candidate_id and self.candidate.company_id != self.company_id:
            raise ValidationError("Shared candidate must belong to the same company.")
        if self.job_id and self.job.company_id != self.company_id:
            raise ValidationError("Shared job must belong to the same company.")
        if self.client_id and self.client.company_id != self.company_id:
            raise ValidationError("Shared client must belong to the same company.")
        if (
            self.shared_with_user_id
            and self.shared_with_user.company_id is not None
            and self.shared_with_user.company_id != self.company_id
        ):
            raise ValidationError("Client user must belong to the same company.")


class ClientFeedback(TenantScopedMixin):
    """Audit-grade comment / shortlist / approval entry posted by a Client user."""

    class FeedbackAction(models.TextChoices):
        COMMENT = "comment", "Comment"
        SHORTLISTED = "shortlisted", "Shortlisted"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="client_feedback_entries",
    )
    shared_candidate = models.ForeignKey(
        SharedCandidateRecord,
        on_delete=models.CASCADE,
        related_name="feedback_entries",
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="client_feedback_authored",
    )
    action = models.CharField(
        max_length=20,
        choices=FeedbackAction.choices,
        default=FeedbackAction.COMMENT,
    )
    comment = models.TextField()

    class Meta:
        db_table = "client_feedback"
        ordering = ["-created_at"]

    def clean(self) -> None:
        if self.shared_candidate_id and self.shared_candidate.company_id != self.company_id:
            raise ValidationError("ClientFeedback shared_candidate must belong to same company.")


class HireConfidenceReport(TenantScopedMixin):
    """Single-page AI synthesis combining all hiring rounds with traceable evidence."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="hire_confidence_reports",
    )
    application = models.ForeignKey(
        "jobs.Application",
        on_delete=models.CASCADE,
        related_name="hire_confidence_reports",
    )
    candidate = models.ForeignKey(
        "candidates.Candidate",
        on_delete=models.CASCADE,
        related_name="hire_confidence_reports",
    )
    generated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="generated_confidence_reports",
    )
    ai_evaluation = models.ForeignKey(
        "ai_gateway.AIEvaluation",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="hire_confidence_reports",
    )
    confidence_score = models.DecimalField(max_digits=5, decimal_places=2, default=0.0)
    recommendation = models.CharField(max_length=60, default="Proceed with HR Review")
    summary = models.TextField()
    stage_scores_json = models.JSONField(default=dict, blank=True)
    evidence_json = models.JSONField(default=dict, blank=True)
    model_version = models.CharField(max_length=80, blank=True)

    class Meta:
        db_table = "hire_confidence_reports"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company", "application", "created_at"], name="hcr_co_app_cr_idx"),
        ]

    def clean(self) -> None:
        if self.application_id and self.application.company_id != self.company_id:
            raise ValidationError("HireConfidenceReport application must belong to same company.")
        if self.candidate_id and self.candidate.company_id != self.company_id:
            raise ValidationError("HireConfidenceReport candidate must belong to same company.")


class HRInterview(TenantScopedMixin):
    """Scheduled HR final interview with Teams/Meet link & mandatory reasoned outcome."""

    class MeetingProvider(models.TextChoices):
        MICROSOFT_TEAMS = "microsoft_teams", "Microsoft Teams"
        GOOGLE_MEET = "google_meet", "Google Meet"

    class ScheduleStatus(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    class DecisionStatus(models.TextChoices):
        PENDING = "pending", "Pending Decision"
        SELECTED = "selected", "Selected"
        REJECTED = "rejected", "Rejected"
        ON_HOLD = "on_hold", "On Hold"

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="hr_interviews",
    )
    application = models.ForeignKey(
        "jobs.Application",
        on_delete=models.CASCADE,
        related_name="hr_interviews",
    )
    candidate = models.ForeignKey(
        "candidates.Candidate",
        on_delete=models.CASCADE,
        related_name="hr_interviews",
    )
    job = models.ForeignKey(
        "jobs.Job",
        on_delete=models.CASCADE,
        related_name="hr_interviews",
    )
    hr_reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_hr_interviews",
    )
    scheduled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="scheduled_hr_interviews",
    )
    scheduled_start_at = models.DateTimeField(db_index=True)
    duration_minutes = models.PositiveSmallIntegerField(default=30)
    meeting_provider = models.CharField(
        max_length=24,
        choices=MeetingProvider.choices,
        default=MeetingProvider.MICROSOFT_TEAMS,
    )
    meeting_link = models.CharField(max_length=500, blank=True)
    calendar_event_id = models.CharField(max_length=180, blank=True)
    calendar_sync_mode = models.CharField(max_length=20, default="mock")
    status = models.CharField(
        max_length=24,
        choices=ScheduleStatus.choices,
        default=ScheduleStatus.SCHEDULED,
        db_index=True,
    )
    final_decision = models.CharField(
        max_length=24,
        choices=DecisionStatus.choices,
        default=DecisionStatus.PENDING,
        db_index=True,
    )
    decision_reason = models.TextField(blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="decided_hr_interviews",
    )
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "hr_interviews"
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["company", "final_decision", "created_at"],
                name="hriv_co_dec_idx",
            ),
        ]

    def clean(self) -> None:
        if self.application_id and self.application.company_id != self.company_id:
            raise ValidationError("HRInterview.application must belong to same company.")
        if self.candidate_id and self.candidate.company_id != self.company_id:
            raise ValidationError("HRInterview.candidate must belong to same company.")
        if self.job_id and self.job.company_id != self.company_id:
            raise ValidationError("HRInterview.job must belong to same company.")
        if (
            self.hr_reviewer_id
            and self.hr_reviewer.company_id is not None
            and self.hr_reviewer.company_id != self.company_id
        ):
            raise ValidationError("HR reviewer must belong to same company.")


class HRFeedback(TenantScopedMixin):
    """Structured HR interview feedback & mandatory selection/rejection/on-hold rationale."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="hr_feedback_entries",
    )
    hr_interview = models.ForeignKey(
        HRInterview,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="feedback_entries",
    )
    application = models.ForeignKey(
        "jobs.Application",
        on_delete=models.CASCADE,
        related_name="hr_feedback_entries",
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="authored_hr_feedback",
    )
    decision = models.CharField(
        max_length=24,
        choices=HRInterview.DecisionStatus.choices,
    )
    communication_rating = models.PositiveSmallIntegerField(default=4)
    culture_fit_rating = models.PositiveSmallIntegerField(default=4)
    compensation_alignment = models.CharField(max_length=240, blank=True)
    feedback_notes = models.TextField()
    decision_reason = models.TextField()

    class Meta:
        db_table = "hr_feedback"
        ordering = ["-created_at"]

    def clean(self) -> None:
        if self.application_id and self.application.company_id != self.company_id:
            raise ValidationError("HRFeedback.application must belong to same company.")
        if self.hr_interview_id and self.hr_interview.company_id != self.company_id:
            raise ValidationError("HRFeedback.hr_interview must belong to same company.")
