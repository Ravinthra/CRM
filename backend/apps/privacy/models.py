"""Tenant-scoped RetentionRunLog & CandidateDeletionRequest audit models."""

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import TenantScopedMixin


class RetentionRunLog(TenantScopedMixin):
    """Per-company ledger of scheduled or manual recording/clip retention cleanups."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="retention_run_logs",
    )
    triggered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="triggered_retention_runs",
    )
    retention_days_used = models.PositiveIntegerField(default=90)
    recordings_purged = models.PositiveIntegerField(default=0)
    proctoring_clips_purged = models.PositiveIntegerField(default=0)
    id_photos_purged = models.PositiveIntegerField(default=0)
    bytes_freed = models.PositiveBigIntegerField(default=0)
    notes = models.TextField(blank=True)

    class Meta:
        db_table = "privacy_retention_runs"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company", "created_at"], name="priv_ret_co_cr_idx"),
        ]

    def clean(self) -> None:
        if (
            self.triggered_by_id
            and self.triggered_by.company_id is not None
            and self.triggered_by.company_id != self.company_id
        ):
            raise ValidationError("RetentionRunLog.triggered_by must belong to the same company.")


class CandidateDeletionRequest(TenantScopedMixin):
    """Anonymized compliance proof for Candidate DPDP self-service erasure requests."""

    class DeletionStatus(models.TextChoices):
        COMPLETED = "completed", "Completed & Anonymized"
        REJECTED = "rejected", "Rejected"

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="deletion_requests",
    )
    candidate_id_ref = models.UUIDField(db_index=True)
    candidate_email_hash = models.CharField(max_length=64)
    reason = models.TextField()
    status = models.CharField(
        max_length=20,
        choices=DeletionStatus.choices,
        default=DeletionStatus.COMPLETED,
        db_index=True,
    )
    files_removed_count = models.PositiveIntegerField(default=0)
    completed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "privacy_deletion_requests"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company", "created_at"], name="priv_del_co_cr_idx"),
        ]
