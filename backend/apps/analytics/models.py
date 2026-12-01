"""Tenant-scoped RecruitmentCost ledger supporting transparent Cost-per-Hire KPIs."""

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from apps.core.models import TenantScopedMixin


class CostCategory(models.TextChoices):
    JOB_BOARD = "job_board", "Job Portal / Ads Spend"
    AGENCY_FEE = "agency_fee", "Staffing / Agency Fee"
    INTERVIEWER_COST = "interviewer_cost", "Recruiter & Panel Effort"
    ASSESSMENT_INFRA = "assessment_infra", "Assessment & Proctoring Infra"
    EVENT = "event", "Hiring Event / Campus Drive"
    OTHER = "other", "Other Hiring Expense"


class RecruitmentCost(TenantScopedMixin):
    """Per-company recruitment expense record rolled into Cost-per-Hire calculations."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="recruitment_costs",
    )
    job = models.ForeignKey(
        "jobs.Job",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recruitment_costs",
    )
    source_code = models.CharField(max_length=40, blank=True)
    category = models.CharField(
        max_length=32,
        choices=CostCategory.choices,
        default=CostCategory.JOB_BOARD,
        db_index=True,
    )
    description = models.CharField(max_length=240)
    amount_inr = models.PositiveBigIntegerField()
    incurred_on = models.DateField(default=timezone.localdate, db_index=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recorded_recruitment_costs",
    )

    class Meta:
        db_table = "recruitment_costs"
        ordering = ["-incurred_on", "-created_at"]
        indexes = [
            models.Index(fields=["company", "incurred_on"], name="rcost_co_dt_idx"),
            models.Index(fields=["company", "job"], name="rcost_co_job_idx"),
        ]

    def clean(self) -> None:
        if self.job_id and self.job.company_id != self.company_id:
            raise ValidationError("RecruitmentCost.job must belong to the same company.")
        if (
            self.recorded_by_id
            and self.recorded_by.company_id is not None
            and self.recorded_by.company_id != self.company_id
        ):
            raise ValidationError("RecruitmentCost.recorded_by must belong to the same company.")
        if self.amount_inr <= 0:
            raise ValidationError("Recruitment cost amount_inr must be positive.")

    def __str__(self) -> str:
        return f"{self.category}: INR {self.amount_inr} ({self.company_id})"
