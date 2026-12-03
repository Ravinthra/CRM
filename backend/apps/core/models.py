"""Abstract base models & core scheduler execution audit log."""

import uuid

from django.db import models
from django.db.models import Q


class TimeStampedModel(models.Model):
    """Abstract UUID primary-key and timestamp mixin."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class TenantScopedMixin(TimeStampedModel):
    """Abstract contract for tenant-owned models starting in Phase 1.

    Subclasses in Phase 1+ bind an explicit non-null ForeignKey `company` (`company_id` column)
    to `tenants.Company` and use tenant-filtered managers so cross-company queries are prevented.
    """

    class Meta:
        abstract = True


class JobExecutionLog(TimeStampedModel):
    """Idempotent execution & audit record for HTTP-triggered /jobs/* cron endpoints."""

    class Status(models.TextChoices):
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    job_name = models.CharField(max_length=64, db_index=True)
    idempotency_key = models.CharField(max_length=128, blank=True, db_index=True)
    company_id = models.UUIDField(null=True, blank=True, db_index=True)
    triggered_by = models.CharField(max_length=64, default="scheduler")
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.COMPLETED)
    result_summary_json = models.JSONField(default=dict)
    duration_ms = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "scheduler_job_executions"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=("job_name", "idempotency_key"),
                condition=Q(idempotency_key__gt=""),
                name="uq_scheduler_job_idempotency",
            )
        ]
