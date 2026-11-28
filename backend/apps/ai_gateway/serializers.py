"""Serializers for AI Gateway evaluation and token/cost ledger."""

from rest_framework import serializers

from apps.ai_gateway.models import AIEvaluation


class AIEvaluationSerializer(serializers.ModelSerializer):
    class Meta:
        model = AIEvaluation
        fields = [
            "id",
            "module",
            "operation",
            "target_type",
            "target_id",
            "adapter_mode",
            "model_version",
            "prompt_version",
            "score",
            "reason",
            "evidence_json",
            "prompt_tokens",
            "completion_tokens",
            "estimated_cost_inr",
            "status",
            "created_at",
        ]
