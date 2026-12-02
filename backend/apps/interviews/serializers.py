"""DRF Serializers for M5 Scheduling, Availability, Recording, Transcript & Scorecard."""

from __future__ import annotations

from rest_framework import serializers

from apps.interviews.models import (
    CalendarProvider,
    Interview,
    InterviewerAvailability,
    InterviewMode,
    InterviewRecording,
    InterviewScorecard,
    InterviewTranscript,
)


class InterviewerAvailabilityCreateSerializer(serializers.Serializer):
    start_at = serializers.DateTimeField()
    end_at = serializers.DateTimeField()
    timezone = serializers.CharField(max_length=64, default="Asia/Kolkata", required=False)
    calendar_provider = serializers.ChoiceField(
        choices=CalendarProvider.choices,
        default=CalendarProvider.MICROSOFT_OUTLOOK,
    )
    job_id = serializers.UUIDField(required=False, allow_null=True)
    interviewer_id = serializers.UUIDField(required=False, allow_null=True)


class InterviewerAvailabilitySerializer(serializers.ModelSerializer):
    interviewer_name = serializers.CharField(source="interviewer.full_name", read_only=True)
    job_title = serializers.SerializerMethodField()

    class Meta:
        model = InterviewerAvailability
        fields = [
            "id",
            "company_id",
            "interviewer_id",
            "interviewer_name",
            "job_id",
            "job_title",
            "start_at",
            "end_at",
            "timezone",
            "calendar_provider",
            "is_booked",
            "created_at",
        ]

    def get_job_title(self, obj: InterviewerAvailability) -> str:
        return obj.job.title if obj.job_id else "All Roles"


class InterviewScheduleSerializer(serializers.Serializer):
    application_id = serializers.UUIDField()
    title = serializers.CharField(max_length=200, required=False, allow_blank=True)
    mode = serializers.ChoiceField(
        choices=InterviewMode.choices,
        default=InterviewMode.AI_VOICE_VIDEO,
    )
    question_count = serializers.IntegerField(min_value=8, max_value=12, default=8)
    duration_minutes = serializers.IntegerField(min_value=20, max_value=30, default=25)
    calendar_provider = serializers.ChoiceField(
        choices=CalendarProvider.choices,
        default=CalendarProvider.MICROSOFT_OUTLOOK,
    )
    interviewer_id = serializers.UUIDField(required=False, allow_null=True)
    slot_id = serializers.UUIDField(required=False, allow_null=True)
    scheduled_start_at = serializers.DateTimeField(required=False, allow_null=True)


class InterviewStaffUpdateSerializer(serializers.Serializer):
    human_notes = serializers.CharField(required=False, allow_blank=False)
    interviewer_id = serializers.UUIDField(required=False, allow_null=True)


class InterviewNoShowSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class CandidateSlotBookSerializer(serializers.Serializer):
    slot_id = serializers.UUIDField()
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class CandidateConsentSerializer(serializers.Serializer):
    accepted = serializers.BooleanField()


class CandidateTurnSubmitSerializer(serializers.Serializer):
    question_index = serializers.IntegerField(min_value=0)
    answer_text = serializers.CharField(allow_blank=False)
    duration_seconds = serializers.IntegerField(min_value=0, default=0, required=False)
    used_voice = serializers.BooleanField(default=False, required=False)


class InterviewScorecardSerializer(serializers.ModelSerializer):
    human_reviewer_name = serializers.SerializerMethodField()

    class Meta:
        model = InterviewScorecard
        fields = [
            "id",
            "technical_score",
            "problem_solving_score",
            "practical_score",
            "communication_score",
            "confidence_score",
            "weighted_total_score",
            "passed",
            "strengths_json",
            "weak_areas_json",
            "evidence_json",
            "summary_reason",
            "model_version",
            "ai_evaluation_id",
            "human_reviewer_name",
            "human_notes",
            "human_reviewed_at",
            "created_at",
        ]

    def get_human_reviewer_name(self, obj: InterviewScorecard) -> str:
        return obj.human_reviewer.full_name if obj.human_reviewer_id else ""


class InterviewTranscriptSerializer(serializers.ModelSerializer):
    class Meta:
        model = InterviewTranscript
        fields = [
            "id",
            "turns_json",
            "full_transcript_text",
            "speech_adapter_mode",
            "language",
            "updated_at",
        ]


class InterviewRecordingMetaSerializer(serializers.ModelSerializer):
    class Meta:
        model = InterviewRecording
        fields = [
            "id",
            "content_type",
            "size_bytes",
            "duration_seconds",
            "storage_mode",
            "consent_verified",
            "created_at",
        ]


class InterviewStaffSerializer(serializers.ModelSerializer):
    job_title = serializers.CharField(source="job.title", read_only=True)
    candidate_name = serializers.CharField(source="candidate.full_name", read_only=True)
    candidate_email = serializers.EmailField(source="candidate.email", read_only=True)
    interviewer_name = serializers.SerializerMethodField()
    scheduled_by_name = serializers.SerializerMethodField()
    scorecard = InterviewScorecardSerializer(read_only=True)
    transcript = serializers.SerializerMethodField()
    recordings = serializers.SerializerMethodField()
    can_view_recordings = serializers.SerializerMethodField()

    class Meta:
        model = Interview
        fields = [
            "id",
            "company_id",
            "application_id",
            "job_id",
            "job_title",
            "candidate_id",
            "candidate_name",
            "candidate_email",
            "interviewer_id",
            "interviewer_name",
            "scheduled_by_name",
            "slot_id",
            "round_number",
            "round_type",
            "title",
            "mode",
            "status",
            "question_count",
            "duration_minutes",
            "scheduled_start_at",
            "scheduled_end_at",
            "calendar_provider",
            "calendar_sync_mode",
            "external_calendar_event_id",
            "meeting_link",
            "reschedule_count",
            "no_show_count",
            "recording_consent_accepted",
            "recording_consent_at",
            "recording_withdrawn_at",
            "started_at",
            "completed_at",
            "passed",
            "scorecard",
            "transcript",
            "recordings",
            "can_view_recordings",
            "created_at",
        ]

    def _allow_media(self) -> bool:
        return bool(self.context.get("allow_recordings", False))

    def get_interviewer_name(self, obj: Interview) -> str:
        return obj.interviewer.full_name if obj.interviewer_id else "AI Round 1 Panel"

    def get_scheduled_by_name(self, obj: Interview) -> str:
        return obj.scheduled_by.full_name if obj.scheduled_by_id else ""

    def get_can_view_recordings(self, _obj: Interview) -> bool:
        return self._allow_media()

    def get_transcript(self, obj: Interview) -> dict | None:
        if not self._allow_media():
            return None
        tr = getattr(obj, "transcript", None)
        return InterviewTranscriptSerializer(tr).data if tr is not None else None

    def get_recordings(self, obj: Interview) -> list[dict]:
        if not self._allow_media():
            return []
        return InterviewRecordingMetaSerializer(obj.recordings.all(), many=True).data


class InterviewCandidateSerializer(serializers.ModelSerializer):
    job_title = serializers.CharField(source="job.title", read_only=True)
    interviewer_name = serializers.SerializerMethodField()
    can_book = serializers.SerializerMethodField()
    can_reschedule = serializers.SerializerMethodField()
    questions = serializers.SerializerMethodField()
    transcript = serializers.SerializerMethodField()
    scorecard = serializers.SerializerMethodField()

    class Meta:
        model = Interview
        fields = [
            "id",
            "application_id",
            "job_id",
            "job_title",
            "interviewer_name",
            "round_number",
            "round_type",
            "title",
            "mode",
            "status",
            "question_count",
            "duration_minutes",
            "scheduled_start_at",
            "scheduled_end_at",
            "calendar_provider",
            "meeting_link",
            "reschedule_count",
            "no_show_count",
            "can_book",
            "can_reschedule",
            "recording_consent_accepted",
            "recording_consent_at",
            "recording_withdrawn_at",
            "current_question_index",
            "started_at",
            "completed_at",
            "passed",
            "questions",
            "transcript",
            "scorecard",
            "created_at",
        ]

    def get_interviewer_name(self, obj: Interview) -> str:
        return obj.interviewer.full_name if obj.interviewer_id else "AI Interviewer"

    def get_can_book(self, obj: Interview) -> bool:
        return obj.status in {"pending_slot", "no_show_retry"}

    def get_can_reschedule(self, obj: Interview) -> bool:
        return obj.status in {"scheduled", "rescheduled"} and obj.reschedule_count < 1

    def get_questions(self, obj: Interview) -> list[dict]:
        # Strip expected_keywords from candidate responses
        return [
            {
                "index": q.get("index", idx),
                "dimension": q.get("dimension", "technical"),
                "question_text": q.get("question_text", ""),
                "is_followup": bool(q.get("is_followup")),
            }
            for idx, q in enumerate(obj.questions_json or [])
        ]

    def get_transcript(self, obj: Interview) -> dict | None:
        tr = getattr(obj, "transcript", None)
        return InterviewTranscriptSerializer(tr).data if tr is not None else None

    def get_scorecard(self, obj: Interview) -> dict | None:
        if obj.status != "completed":
            return None
        sc = getattr(obj, "scorecard", None)
        return InterviewScorecardSerializer(sc).data if sc is not None else None
