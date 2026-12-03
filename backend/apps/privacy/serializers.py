"""DRF serializers for Privacy Governance, Retention Logs & Candidate Erasure."""

from __future__ import annotations

from rest_framework import serializers

from apps.privacy.models import CandidateDeletionRequest, RetentionRunLog


class RetentionRunLogSerializer(serializers.ModelSerializer):
    triggered_by_name = serializers.CharField(
        source="triggered_by.full_name", read_only=True, default="Scheduler Retention Job"
    )

    class Meta:
        model = RetentionRunLog
        fields = [
            "id",
            "retention_days_used",
            "recordings_purged",
            "proctoring_clips_purged",
            "id_photos_purged",
            "bytes_freed",
            "notes",
            "triggered_by_name",
            "created_at",
        ]


class CandidateDeletionRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = CandidateDeletionRequest
        fields = [
            "id",
            "candidate_id_ref",
            "candidate_email_hash",
            "reason",
            "status",
            "files_removed_count",
            "completed_at",
        ]


class CandidateDeletionSubmitSerializer(serializers.Serializer):
    confirm = serializers.BooleanField()
    reason = serializers.CharField(max_length=500)
