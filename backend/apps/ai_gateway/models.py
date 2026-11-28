"""Shared AI Gateway evaluation, token usage, and INR cost ledger models."""

from __future__ import annotations

from decimal import Decimal

from django.db import models

from apps.core.models import TenantScopedMixin


class AIEvaluation(TenantScopedMixin):
    """Persistent, tenant-scoped audit record for every shared AI gateway invocation."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="ai_evaluations",
    )
    module = models.CharField(max_length=40, db_index=True)
    operation = models.CharField(max_length=60)
    target_type = models.CharField(max_length=60)
    target_id = models.CharField(max_length=64, db_index=True)
    adapter_mode = models.CharField(max_length=20, default="mock")
    model_version = models.CharField(max_length=80)
    prompt_version = models.CharField(max_length=40, default="v1")
    score = models.FloatField(null=True, blank=True)
    reason = models.TextField(blank=True)
    evidence_json = models.JSONField(default=dict, blank=True)
    prompt_tokens = models.PositiveIntegerField(default=0)
    completion_tokens = models.PositiveIntegerField(default=0)
    estimated_cost_inr = models.DecimalField(
        max_digits=10,
        decimal_places=4,
        default=Decimal("0.0000"),
    )
    status = models.CharField(max_length=20, default="completed")
    error_message = models.TextField(blank=True)

    class Meta:
        db_table = "ai_evaluations"
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["company", "module", "created_at"],
                name="ai_eval_company_mod_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.module}.{self.operation} ({self.model_version}) [{self.status}]"
