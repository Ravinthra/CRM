"""DRF serializers for Analytics Cost Ledger and OpenAPI contracts."""

from __future__ import annotations

from django.utils import timezone
from rest_framework import serializers

from apps.analytics.models import CostCategory, RecruitmentCost


class RecruitmentCostSerializer(serializers.ModelSerializer):
    job_title = serializers.CharField(source="job.title", read_only=True, default="")
    recorded_by_name = serializers.CharField(
        source="recorded_by.full_name", read_only=True, default=""
    )

    class Meta:
        model = RecruitmentCost
        fields = [
            "id",
            "job_id",
            "job_title",
            "source_code",
            "category",
            "description",
            "amount_inr",
            "incurred_on",
            "recorded_by_name",
            "created_at",
        ]


class RecruitmentCostCreateSerializer(serializers.Serializer):
    job_id = serializers.UUIDField(required=False, allow_null=True)
    source_code = serializers.CharField(max_length=40, required=False, allow_blank=True, default="")
    category = serializers.ChoiceField(
        choices=CostCategory.choices, default=CostCategory.JOB_BOARD
    )
    description = serializers.CharField(max_length=240)
    amount_inr = serializers.IntegerField(min_value=1)
    incurred_on = serializers.DateField(required=False, default=timezone.localdate)
