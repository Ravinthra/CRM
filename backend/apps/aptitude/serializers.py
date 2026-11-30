"""DRF serializers for M4 Question Bank, Aptitude Tests, Proctoring, and Reviews."""

from __future__ import annotations

from rest_framework import serializers

from apps.aptitude.models import (
    AptitudeTest,
    ProctoringViolation,
    Question,
    TestAnswer,
    TestAttempt,
    ViolationType,
)


class QuestionSerializer(serializers.ModelSerializer):
    created_by_email = serializers.SerializerMethodField()

    class Meta:
        model = Question
        fields = [
            "id",
            "topic",
            "difficulty",
            "question_text",
            "options_json",
            "correct_option_index",
            "marks",
            "explanation",
            "is_active",
            "created_by_email",
            "created_at",
        ]
        read_only_fields = ["id", "created_by_email", "created_at"]

    def get_created_by_email(self, obj: Question) -> str:
        return obj.created_by.email if obj.created_by_id else ""

    def validate(self, attrs):
        opts = attrs.get("options_json", getattr(self.instance, "options_json", []))
        idx = attrs.get("correct_option_index", getattr(self.instance, "correct_option_index", 0))
        if not isinstance(opts, list) or len(opts) < 2:
            raise serializers.ValidationError("Provide at least 2 non-empty answer options.")
        if any(not str(x).strip() for x in opts):
            raise serializers.ValidationError("Answer options must not be empty.")
        if idx < 0 or idx >= len(opts):
            raise serializers.ValidationError("correct_option_index must point to an option.")
        return attrs


class QuestionBulkImportSerializer(serializers.Serializer):
    items = QuestionSerializer(many=True, required=False)
    csv_text = serializers.CharField(required=False, allow_blank=True, default="")


class AptitudeTestSerializer(serializers.ModelSerializer):
    job_id = serializers.UUIDField(write_only=False)
    job_title = serializers.CharField(source="job.title", read_only=True)
    attempts_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = AptitudeTest
        fields = [
            "id",
            "job_id",
            "job_title",
            "title",
            "instructions",
            "duration_minutes",
            "pass_mark_percent",
            "easy_count",
            "medium_count",
            "hard_count",
            "randomize_questions",
            "invite_validity_hours",
            "is_active",
            "attempts_count",
            "created_at",
        ]
        read_only_fields = ["id", "job_title", "attempts_count", "created_at"]


class AptitudeInviteSerializer(serializers.Serializer):
    application_id = serializers.UUIDField()
    validity_hours = serializers.IntegerField(min_value=1, max_value=720, required=False)


class ProctoringViolationSerializer(serializers.ModelSerializer):
    has_evidence = serializers.SerializerMethodField()

    class Meta:
        model = ProctoringViolation
        fields = [
            "id",
            "violation_type",
            "strike_number",
            "points_deducted",
            "evidence_type",
            "has_evidence",
            "evidence_content_type",
            "evidence_size_bytes",
            "is_eye_gaze_only",
            "details",
            "occurred_at",
        ]

    def get_has_evidence(self, obj: ProctoringViolation) -> bool:
        return bool(obj.evidence_file_path)


class CandidatePaperQuestionSerializer(serializers.Serializer):
    question_id = serializers.CharField()
    order = serializers.IntegerField()
    topic = serializers.CharField()
    difficulty = serializers.CharField()
    question_text = serializers.CharField()
    options = serializers.ListField(child=serializers.CharField())
    marks = serializers.IntegerField()


class TestAnswerSummarySerializer(serializers.ModelSerializer):
    question_text = serializers.CharField(source="question.question_text", read_only=True)
    topic = serializers.CharField(source="question.topic", read_only=True)

    class Meta:
        model = TestAnswer
        fields = [
            "id",
            "question_id",
            "question_text",
            "topic",
            "selected_option_index",
            "is_correct",
            "time_spent_seconds",
        ]


class TestAttemptStaffSerializer(serializers.ModelSerializer):
    test_title = serializers.CharField(source="test.title", read_only=True)
    job_id = serializers.UUIDField(source="test.job_id", read_only=True)
    job_title = serializers.CharField(source="test.job.title", read_only=True)
    duration_minutes = serializers.IntegerField(source="test.duration_minutes", read_only=True)
    candidate_name = serializers.CharField(source="candidate.full_name", read_only=True)
    candidate_email = serializers.CharField(source="candidate.email", read_only=True)
    application_status = serializers.CharField(source="application.status", read_only=True)
    reviewed_by_email = serializers.SerializerMethodField()
    violations = ProctoringViolationSerializer(many=True, read_only=True)
    answers = TestAnswerSummarySerializer(many=True, read_only=True)

    class Meta:
        model = TestAttempt
        fields = [
            "id",
            "test_id",
            "test_title",
            "job_id",
            "job_title",
            "duration_minutes",
            "application_id",
            "application_status",
            "candidate_id",
            "candidate_name",
            "candidate_email",
            "invite_token",
            "invite_expires_at",
            "status",
            "camera_ready",
            "microphone_ready",
            "screen_share_ready",
            "id_photo_checked",
            "rules_accepted",
            "recording_consent_accepted",
            "started_at",
            "deadline_at",
            "submitted_at",
            "total_questions",
            "correct_count",
            "wrong_count",
            "skipped_count",
            "score_percentage",
            "total_time_seconds",
            "violation_count",
            "integrity_score",
            "is_flagged",
            "strike_action_applied",
            "integrity_review_status",
            "reviewed_by_email",
            "review_decision_reason",
            "reviewed_at",
            "passed",
            "violations",
            "answers",
            "created_at",
        ]

    def get_reviewed_by_email(self, obj: TestAttempt) -> str:
        return obj.reviewed_by.email if obj.reviewed_by_id else ""


class CandidateAttemptSerializer(serializers.ModelSerializer):
    """Candidate-facing serializer stripping answer keys and staff review notes."""

    test_title = serializers.CharField(source="test.title", read_only=True)
    instructions = serializers.CharField(source="test.instructions", read_only=True)
    job_title = serializers.CharField(source="test.job.title", read_only=True)
    duration_minutes = serializers.IntegerField(source="test.duration_minutes", read_only=True)
    question_paper = serializers.SerializerMethodField()
    saved_answers = serializers.SerializerMethodField()
    violations = ProctoringViolationSerializer(many=True, read_only=True)
    strike_policy = serializers.SerializerMethodField()

    class Meta:
        model = TestAttempt
        fields = [
            "id",
            "test_id",
            "test_title",
            "instructions",
            "job_title",
            "duration_minutes",
            "invite_expires_at",
            "status",
            "camera_ready",
            "microphone_ready",
            "screen_share_ready",
            "id_photo_checked",
            "rules_accepted",
            "recording_consent_accepted",
            "started_at",
            "deadline_at",
            "submitted_at",
            "total_questions",
            "correct_count",
            "wrong_count",
            "skipped_count",
            "score_percentage",
            "violation_count",
            "integrity_score",
            "is_flagged",
            "strike_action_applied",
            "integrity_review_status",
            "passed",
            "strike_policy",
            "question_paper",
            "saved_answers",
            "violations",
        ]

    def get_question_paper(self, obj: TestAttempt) -> list[dict]:
        # Only expose randomized questions after passing all mandatory pre-test readiness checks
        if obj.status == "invited":
            return []
        return list(obj.question_paper_json or [])

    def get_saved_answers(self, obj: TestAttempt) -> dict[str, int | None]:
        return {str(a.question_id): a.selected_option_index for a in obj.answers.all()}

    def get_strike_policy(self, obj: TestAttempt) -> str:
        settings_obj = getattr(obj.company, "settings", None)
        return settings_obj.proctoring_strike_action if settings_obj else "freeze"


class AttemptStartSerializer(serializers.Serializer):
    camera_ready = serializers.BooleanField()
    microphone_ready = serializers.BooleanField()
    screen_share_ready = serializers.BooleanField()
    id_photo_checked = serializers.BooleanField()
    rules_accepted = serializers.BooleanField()
    recording_consent_accepted = serializers.BooleanField()
    id_photo_file = serializers.FileField(required=False, allow_null=True)


class AttemptAnswerSerializer(serializers.Serializer):
    question_id = serializers.UUIDField()
    selected_option_index = serializers.IntegerField(min_value=0, allow_null=True)
    time_spent_seconds = serializers.IntegerField(min_value=0, default=10)


class ViolationReportSerializer(serializers.Serializer):
    violation_type = serializers.ChoiceField(choices=ViolationType.choices)
    evidence_type = serializers.ChoiceField(
        choices=[("screenshot", "Screenshot"), ("clip_10s", "10s Video Clip")],
        default="screenshot",
    )
    evidence_file = serializers.FileField(required=False, allow_null=True)
    details = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class ProctoringReviewSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=[("valid", "Valid"), ("malpractice", "Malpractice")])
    reason = serializers.CharField(max_length=1000, allow_blank=True, default="")
