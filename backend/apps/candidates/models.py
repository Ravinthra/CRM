"""Tenant-scoped Candidate, Skill, TalentPool, and AI Screening models."""

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.crypto import (
    compute_email_hmac,
    compute_phone_hmac,
    decrypt_pii,
    encrypt_pii,
    mask_email,
    mask_phone,
    normalize_email,
    normalize_indian_phone,
)
from apps.core.models import TenantScopedMixin


class Candidate(TenantScopedMixin):
    """Canonical candidate profile scoped strictly to one company_id."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="candidates",
    )
    portal_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="candidate_profiles",
    )
    full_name = models.CharField(max_length=160)
    email_encrypted = models.TextField(blank=True)
    email_hmac = models.CharField(max_length=64, blank=True, db_index=True)
    email_masked = models.CharField(max_length=160, blank=True)
    phone_encrypted = models.TextField(blank=True)
    phone_hmac = models.CharField(max_length=64, blank=True, db_index=True)
    phone_last4 = models.CharField(max_length=4, blank=True)
    primary_source_code = models.CharField(max_length=40, default="career_page")

    # Phase 3 parsed profile & talent pool fields
    location = models.CharField(max_length=160, blank=True)
    total_experience_years = models.FloatField(default=0.0)
    current_role = models.CharField(max_length=160, blank=True)
    current_company = models.CharField(max_length=160, blank=True)
    highest_qualification = models.CharField(max_length=200, blank=True)
    college_name = models.CharField(max_length=200, blank=True)
    expected_ctc_inr = models.PositiveBigIntegerField(null=True, blank=True)
    notice_period_days = models.PositiveSmallIntegerField(null=True, blank=True)
    availability = models.CharField(max_length=160, blank=True)
    summary = models.TextField(blank=True)
    projects_json = models.JSONField(default=list, blank=True)
    work_history_json = models.JSONField(default=list, blank=True)
    parsed_cv_text = models.TextField(blank=True)
    parsed_cv_source = models.CharField(max_length=40, blank=True)
    parsed_cv_at = models.DateTimeField(null=True, blank=True)
    cv_embedding_json = models.JSONField(default=list, blank=True)
    is_talent_pool = models.BooleanField(default=False, db_index=True)

    class Meta:
        db_table = "candidates"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company", "phone_hmac"], name="candidates_company_3e8ad8_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "email_hmac"],
                name="uq_candidate_company_email_hmac",
            )
        ]

    def __init__(self, *args, **kwargs) -> None:
        raw_email = kwargs.pop("email", None)
        super().__init__(*args, **kwargs)
        if raw_email is not None:
            self.set_email(raw_email)

    def clean(self) -> None:
        if not self.email_hmac or not self.email_encrypted:
            raise ValidationError("Candidate email is required.")
        if (
            self.portal_user_id
            and self.portal_user.company_id is not None
            and self.portal_user.company_id != self.company_id
        ):
            raise ValidationError("Candidate portal_user must belong to the same company.")

    def set_email(self, raw_email: str) -> str:
        normalized = normalize_email(raw_email)
        if not normalized:
            self.email_encrypted = ""
            self.email_hmac = ""
            self.email_masked = ""
            return ""
        self.email_encrypted = encrypt_pii(normalized)
        self.email_hmac = compute_email_hmac(str(self.company_id), normalized)
        self.email_masked = mask_email(normalized)
        return normalized

    def get_email_decrypted(self) -> str:
        return decrypt_pii(self.email_encrypted) if self.email_encrypted else ""

    def get_email_masked(self) -> str:
        return self.email_masked or "***"

    @property
    def email(self) -> str:
        return self.get_email_decrypted()

    @email.setter
    def email(self, value: str) -> None:
        self.set_email(value)

    @classmethod
    def find_by_email(cls, company, raw_email: str) -> Candidate | None:
        normalized = normalize_email(raw_email)
        if not normalized or company is None:
            return None
        company_id = getattr(company, "id", company)
        digest = compute_email_hmac(str(company_id), normalized)
        return cls.objects.filter(company_id=company_id, email_hmac=digest).first()

    @classmethod
    def owner_q(cls, user) -> models.Q:
        """Build a tenant-safe Q filter matching a Candidate portal user by FK or email HMAC."""
        email_hmac = compute_email_hmac(str(user.company_id), user.email or "")
        q = models.Q(candidate__portal_user=user)
        if email_hmac:
            q |= models.Q(candidate__email_hmac=email_hmac)
        return q

    def set_phone(self, raw_phone: str) -> str:
        normalized = normalize_indian_phone(raw_phone)
        self.phone_encrypted = encrypt_pii(normalized)
        self.phone_hmac = compute_phone_hmac(str(self.company_id), normalized)
        self.phone_last4 = normalized[-4:]
        return normalized

    def get_phone_decrypted(self) -> str:
        return decrypt_pii(self.phone_encrypted) if self.phone_encrypted else ""

    def get_phone_masked(self) -> str:
        if not self.phone_last4:
            return ""
        return mask_phone(f"+91000000{self.phone_last4}")

    def __str__(self) -> str:
        return f"{self.full_name} <{self.email_masked or 'redacted'}>"


class CandidateSkill(TenantScopedMixin):
    """Normalized skill tags extracted from CV or entered manually for a candidate."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="candidate_skills",
    )
    candidate = models.ForeignKey(
        Candidate,
        on_delete=models.CASCADE,
        related_name="skills",
    )
    name = models.CharField(max_length=80)
    normalized_name = models.CharField(max_length=80, db_index=True)
    proficiency = models.CharField(max_length=30, default="intermediate")
    years_experience = models.FloatField(null=True, blank=True)
    source = models.CharField(max_length=30, default="cv_parsed")
    is_verified = models.BooleanField(default=False)

    class Meta:
        db_table = "candidate_skills"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["candidate", "normalized_name"],
                name="uq_candidate_skill_norm",
            ),
        ]

    def clean(self) -> None:
        self.name = (self.name or "").strip()
        self.normalized_name = self.name.lower()
        if self.candidate_id and self.candidate.company_id != self.company_id:
            raise ValidationError("CandidateSkill.company_id must match Candidate.company_id.")


class TalentPoolEntry(TenantScopedMixin):
    """Reusable company talent-pool curation record for warm candidates."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="talent_pool_entries",
    )
    candidate = models.ForeignKey(
        Candidate,
        on_delete=models.CASCADE,
        related_name="talent_pool_entries",
    )
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="added_talent_pool_entries",
    )
    category = models.CharField(max_length=100, default="General Bench")
    tags_json = models.JSONField(default=list, blank=True)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "talent_pool"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "candidate"],
                name="uq_talent_pool_company_candidate",
            ),
        ]

    def clean(self) -> None:
        if self.candidate_id and self.candidate.company_id != self.company_id:
            raise ValidationError("TalentPoolEntry.company_id must match Candidate.company_id.")


class ScreeningOutcome(models.TextChoices):
    SHORTLISTED = "shortlisted", "Shortlisted"
    RECRUITER_REVIEW = "recruiter_review", "Recruiter review"
    NOT_QUALIFIED = "not_qualified", "Not qualified"
    REJECTED = "rejected", "Rejected"


class ScreeningResult(TenantScopedMixin):
    """Evidence-backed AI resume match result, fake-CV flags, and reasoned overrides."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="screening_results",
    )
    job = models.ForeignKey(
        "jobs.Job",
        on_delete=models.CASCADE,
        related_name="screening_results",
    )
    application = models.OneToOneField(
        "jobs.Application",
        on_delete=models.CASCADE,
        related_name="screening_result",
    )
    candidate = models.ForeignKey(
        Candidate,
        on_delete=models.CASCADE,
        related_name="screening_results",
    )
    ai_evaluation = models.ForeignKey(
        "ai_gateway.AIEvaluation",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="screening_results",
    )
    model_version = models.CharField(max_length=80)
    match_score = models.FloatField(default=0.0)
    component_scores_json = models.JSONField(default=dict, blank=True)
    matched_skills_json = models.JSONField(default=list, blank=True)
    missing_skills_json = models.JSONField(default=list, blank=True)
    experience_gap_years = models.FloatField(default=0.0)
    evidence_lines_json = models.JSONField(default=list, blank=True)
    reason_summary = models.TextField()
    recommended_outcome = models.CharField(
        max_length=30,
        choices=ScreeningOutcome.choices,
        db_index=True,
    )
    final_outcome = models.CharField(
        max_length=30,
        choices=ScreeningOutcome.choices,
        db_index=True,
    )
    fake_cv_flagged = models.BooleanField(default=False, db_index=True)
    fake_cv_flags_json = models.JSONField(default=list, blank=True)
    similarity_score = models.FloatField(default=0.0)
    similarity_matched_application_id = models.UUIDField(null=True, blank=True)
    overridden_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="screening_overrides",
    )
    override_reason = models.TextField(blank=True)
    overridden_at = models.DateTimeField(null=True, blank=True)
    screened_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "screening_results"
        ordering = ["-match_score", "-created_at"]
        indexes = [
            models.Index(
                fields=["company", "job", "final_outcome"],
                name="screening_co_job_out_idx",
            ),
            models.Index(
                fields=["company", "fake_cv_flagged"],
                name="screening_co_fake_idx",
            ),
        ]

    def clean(self) -> None:
        if self.job_id and self.job.company_id != self.company_id:
            raise ValidationError("ScreeningResult.company_id must match Job.company_id.")
        if self.application_id and self.application.company_id != self.company_id:
            raise ValidationError("ScreeningResult.company_id must match Application.company_id.")
        if self.candidate_id and self.candidate.company_id != self.company_id:
            raise ValidationError("ScreeningResult.company_id must match Candidate.company_id.")
        if not (self.reason_summary or "").strip():
            raise ValidationError("ScreeningResult must include a non-empty reason_summary.")
        if self.match_score < 0.0 or self.match_score > 100.0:
            raise ValidationError("match_score must be between 0 and 100.")
        if self.overridden_by_id and not (self.override_reason or "").strip():
            raise ValidationError("Manual screening override requires a written override_reason.")
