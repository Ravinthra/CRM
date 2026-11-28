"""Jobs, rounds, sources, applications, status history, and email ingestion models."""

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import TenantScopedMixin


def default_job_screening_weights() -> dict[str, int]:
    return {
        "skills": 40,
        "experience": 25,
        "projects": 15,
        "qualification": 10,
        "other_requirements": 10,
    }


class JobStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    PENDING_APPROVAL = "pending_approval", "Pending approval"
    OPEN = "open", "Open"
    ON_HOLD = "on_hold", "On hold"
    CLOSED_FILLED = "closed_filled", "Closed (filled)"
    CLOSED_CANCELLED = "closed_cancelled", "Closed (cancelled)"


class JobRoundType(models.TextChoices):
    SCREENING = "screening", "AI Resume Screening"
    APTITUDE = "aptitude", "Proctored Aptitude Test"
    AI_ROUND_1 = "ai_round_1", "AI Interview (Round 1)"
    ROUND_2_PRACTICAL = "round_2_practical", "Coding & Practical (Round 2)"
    CLIENT_REVIEW = "client_review", "Client Review"
    HR_INTERVIEW = "hr_interview", "HR Interview"


class ApplicationStatus(models.TextChoices):
    # Main progression statuses (Brief Section 5)
    APPLIED = "applied", "Applied"
    PROFILE_COMPLETE = "profile_complete", "Profile complete"
    SCREENED = "screened", "Screened"
    SHORTLISTED = "shortlisted", "Shortlisted"
    APTITUDE_INVITED = "aptitude_invited", "Aptitude invited"
    APTITUDE_PASSED = "aptitude_passed", "Aptitude passed"
    ROUND_1_SCHEDULED = "round_1_scheduled", "Round 1 scheduled"
    ROUND_1_PASSED = "round_1_passed", "Round 1 passed"
    ROUND_2_PASSED = "round_2_passed", "Round 2 passed"
    CLIENT_APPROVED = "client_approved", "Client approved"
    HR_INTERVIEW = "hr_interview", "HR interview"
    SELECTED = "selected", "Selected"
    OFFER_SENT = "offer_sent", "Offer sent"
    OFFER_ACCEPTED = "offer_accepted", "Offer accepted"
    JOINED = "joined", "Joined"
    # Side statuses (Brief Section 5)
    NOT_QUALIFIED = "not_qualified", "Not qualified"
    REJECTED = "rejected", "Rejected"
    ON_HOLD = "on_hold", "On hold"
    WITHDRAWN = "withdrawn", "Withdrawn"
    OFFER_DECLINED = "offer_declined", "Offer declined"
    NO_SHOW = "no_show", "No-show"
    UNDER_INTEGRITY_REVIEW = "under_integrity_review", "Under integrity review"


class Job(TenantScopedMixin):
    """Tenant-scoped job requisition with annual INR CTC, rounds, and publication flags."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="jobs",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_jobs",
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_jobs",
    )
    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=140)
    department = models.CharField(max_length=100, blank=True)
    description = models.TextField()
    skills_json = models.JSONField(default=list, blank=True)
    min_experience_years = models.PositiveSmallIntegerField(default=0)
    max_experience_years = models.PositiveSmallIntegerField(default=5)
    qualification = models.CharField(max_length=200, blank=True)
    salary_min_inr = models.PositiveBigIntegerField(default=0)
    salary_max_inr = models.PositiveBigIntegerField(default=0)
    location = models.CharField(max_length=160)
    openings_count = models.PositiveIntegerField(default=1)
    is_agency_job = models.BooleanField(default=False)
    blind_screening_enabled = models.BooleanField(default=False)
    screening_weights_json = models.JSONField(default=default_job_screening_weights)
    screening_cutoff_score = models.PositiveSmallIntegerField(default=60)
    status = models.CharField(
        max_length=30,
        choices=JobStatus.choices,
        default=JobStatus.DRAFT,
        db_index=True,
    )
    publish_to_career_page = models.BooleanField(default=True)
    publish_to_job_feeds = models.BooleanField(default=True)
    publish_to_whatsapp = models.BooleanField(default=False)
    approved_at = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "jobs"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company", "status"], name="jobs_company_0582d9_idx"),
            models.Index(fields=["company", "created_by"], name="jobs_company_e97863_idx"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["company", "slug"], name="uq_job_company_slug"),
        ]

    def clean(self) -> None:
        if self.created_by_id and self.created_by.company_id != self.company_id:
            raise ValidationError("Job creator must belong to the same company.")
        if self.approved_by_id and self.approved_by.company_id != self.company_id:
            raise ValidationError("Job approver must belong to the same company.")
        if self.salary_max_inr and self.salary_max_inr < self.salary_min_inr:
            raise ValidationError("Maximum annual INR CTC cannot be less than minimum CTC.")
        if self.max_experience_years < self.min_experience_years:
            raise ValidationError("Maximum experience years cannot be less than minimum years.")

    def __str__(self) -> str:
        return f"{self.title} ({self.status})"


class JobRound(TenantScopedMixin):
    """Configured interview/assessment rounds and pass marks per job."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="job_rounds",
    )
    job = models.ForeignKey(
        Job,
        on_delete=models.CASCADE,
        related_name="rounds",
    )
    round_number = models.PositiveSmallIntegerField()
    round_type = models.CharField(max_length=30, choices=JobRoundType.choices)
    name = models.CharField(max_length=120)
    pass_mark = models.PositiveSmallIntegerField(default=60)
    duration_minutes = models.PositiveSmallIntegerField(default=30)
    is_required = models.BooleanField(default=True)

    class Meta:
        db_table = "job_rounds"
        ordering = ["round_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["job", "round_number"],
                name="uq_job_round_number",
            ),
        ]

    def clean(self) -> None:
        if self.job_id and self.job.company_id != self.company_id:
            raise ValidationError("JobRound.company_id must match Job.company_id.")


class JobSource(TenantScopedMixin):
    """Application source channels and source cost tracking per company."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="job_sources",
    )
    code = models.CharField(max_length=40)
    name = models.CharField(max_length=100)
    source_type = models.CharField(max_length=40, default="organic")
    cost_amount_inr = models.PositiveBigIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "sources"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["company", "code"], name="uq_source_company_code"),
        ]


class JobStatusHistory(TenantScopedMixin):
    """Immutable log of job status transitions."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="job_status_history",
    )
    job = models.ForeignKey(
        Job,
        on_delete=models.CASCADE,
        related_name="status_history",
    )
    from_status = models.CharField(max_length=30, blank=True)
    to_status = models.CharField(max_length=30)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    reason = models.TextField(blank=True)

    class Meta:
        db_table = "job_status_history"
        ordering = ["-created_at"]


class Application(TenantScopedMixin):
    """Job application linking a Candidate to a Job with private CV & duplicate flags."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="applications",
    )
    job = models.ForeignKey(
        Job,
        on_delete=models.CASCADE,
        related_name="applications",
    )
    candidate = models.ForeignKey(
        "candidates.Candidate",
        on_delete=models.CASCADE,
        related_name="applications",
    )
    source = models.ForeignKey(
        JobSource,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="applications",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="submitted_applications",
    )
    status = models.CharField(
        max_length=32,
        choices=ApplicationStatus.choices,
        default=ApplicationStatus.APPLIED,
        db_index=True,
    )
    duplicate_detected = models.BooleanField(default=False)
    duplicate_match_reason = models.CharField(max_length=120, blank=True)
    referral_name = models.CharField(max_length=160, blank=True)
    notes = models.TextField(blank=True)
    cv_file_path = models.CharField(max_length=500, blank=True)
    cv_original_filename = models.CharField(max_length=255, blank=True)
    cv_content_type = models.CharField(max_length=120, blank=True)
    cv_size_bytes = models.PositiveIntegerField(default=0)
    cv_sha256 = models.CharField(max_length=64, blank=True)
    consent_accepted = models.BooleanField(default=False)

    class Meta:
        db_table = "applications"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company", "status"], name="application_company_342cec_idx"),
            models.Index(
                fields=["company", "job", "status"],
                name="application_company_fca6dd_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["job", "candidate"],
                name="uq_application_job_candidate",
            ),
        ]

    def clean(self) -> None:
        if self.job_id and self.job.company_id != self.company_id:
            raise ValidationError("Application.company_id must match Job.company_id.")
        if self.candidate_id and self.candidate.company_id != self.company_id:
            raise ValidationError("Application.company_id must match Candidate.company_id.")


class ApplicationStatusHistory(TenantScopedMixin):
    """Immutable timeline log of application status transitions."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="application_status_history",
    )
    application = models.ForeignKey(
        Application,
        on_delete=models.CASCADE,
        related_name="status_history",
    )
    from_status = models.CharField(max_length=32, blank=True)
    to_status = models.CharField(max_length=32)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    reason = models.TextField(blank=True)

    class Meta:
        db_table = "application_status_history"
        ordering = ["-created_at"]


class EmailIngestionRecord(TenantScopedMixin):
    """Idempotent log of job-portal / career application emails ingested into CRM."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="email_ingestions",
    )
    message_id = models.CharField(max_length=255)
    sender_email = models.EmailField()
    subject = models.CharField(max_length=255, blank=True)
    job = models.ForeignKey(
        Job,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    application = models.ForeignKey(
        Application,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    status = models.CharField(max_length=30, default="processed")
    error_message = models.TextField(blank=True)

    class Meta:
        db_table = "email_ingestion_records"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "message_id"],
                name="uq_email_ingestion_company_msg",
            ),
        ]
