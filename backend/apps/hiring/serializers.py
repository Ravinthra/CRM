"""DRF serializers & OpenAPI contracts for M7 Client Portal and HR Decision workflows."""

from __future__ import annotations

from rest_framework import serializers

from apps.hiring.models import (
    ClientFeedback,
    ClientJobRequest,
    ClientOrganization,
    HireConfidenceReport,
    HRFeedback,
    HRInterview,
    SharedCandidateRecord,
)


class ClientOrganizationSerializer(serializers.ModelSerializer):
    class Meta:
        model = ClientOrganization
        fields = [
            "id",
            "name",
            "contact_email",
            "industry",
            "allow_recording_access",
            "is_active",
            "created_at",
        ]


class ClientOrganizationCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=160)
    contact_email = serializers.EmailField(required=False, allow_blank=True, default="")
    industry = serializers.CharField(required=False, allow_blank=True, max_length=100, default="")
    allow_recording_access = serializers.BooleanField(required=False, default=False)


class ClientJobRequestSerializer(serializers.ModelSerializer):
    client_name = serializers.CharField(source="client.name", read_only=True, default="")
    requested_by_name = serializers.CharField(source="requested_by.full_name", read_only=True)
    converted_job_title = serializers.CharField(
        source="converted_job.title", read_only=True, default=""
    )
    converted_job_status = serializers.CharField(
        source="converted_job.status", read_only=True, default=""
    )

    class Meta:
        model = ClientJobRequest
        fields = [
            "id",
            "client_id",
            "client_name",
            "requested_by_name",
            "title",
            "department",
            "description",
            "skills_json",
            "min_experience_years",
            "max_experience_years",
            "salary_min_inr",
            "salary_max_inr",
            "location",
            "openings_count",
            "status",
            "converted_job_id",
            "converted_job_title",
            "converted_job_status",
            "converted_at",
            "created_at",
        ]


class ClientJobRequestCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    department = serializers.CharField(max_length=100, required=False, default="Engineering")
    description = serializers.CharField()
    skills_json = serializers.ListField(
        child=serializers.CharField(max_length=80), required=False, default=list
    )
    min_experience_years = serializers.IntegerField(min_value=0, max_value=40, default=1)
    max_experience_years = serializers.IntegerField(min_value=0, max_value=50, default=5)
    salary_min_inr = serializers.IntegerField(min_value=0, default=600000)
    salary_max_inr = serializers.IntegerField(min_value=0, default=1800000)
    location = serializers.CharField(max_length=160, required=False, default="Bengaluru, India")
    openings_count = serializers.IntegerField(min_value=1, max_value=200, default=1)
    client_id = serializers.UUIDField(required=False, allow_null=True)


class ConvertClientJobRequestSerializer(serializers.Serializer):
    blind_screening_enabled = serializers.BooleanField(required=False, default=False)


class ClientFeedbackSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source="author.full_name", read_only=True)

    class Meta:
        model = ClientFeedback
        fields = [
            "id",
            "author_name",
            "action",
            "comment",
            "created_at",
        ]


class SharedCandidateSummarySerializer(serializers.ModelSerializer):
    client_name = serializers.CharField(source="client.name", read_only=True, default="")
    candidate_id = serializers.UUIDField(read_only=True)
    candidate_name = serializers.CharField(source="candidate.full_name", read_only=True)
    candidate_role = serializers.CharField(source="candidate.current_role", read_only=True)
    job_id = serializers.UUIDField(read_only=True)
    job_title = serializers.CharField(source="job.title", read_only=True)
    application_id = serializers.UUIDField(read_only=True)
    application_status = serializers.CharField(source="application.status", read_only=True)
    shared_by_name = serializers.CharField(source="shared_by.full_name", read_only=True)
    feedback_entries = ClientFeedbackSerializer(many=True, read_only=True)
    stage_summary = serializers.SerializerMethodField()

    class Meta:
        model = SharedCandidateRecord
        fields = [
            "id",
            "client_id",
            "client_name",
            "application_id",
            "application_status",
            "candidate_id",
            "candidate_name",
            "candidate_role",
            "job_id",
            "job_title",
            "shared_by_name",
            "share_note",
            "allow_recording_access",
            "status",
            "decision_comment",
            "decided_at",
            "stage_summary",
            "feedback_entries",
            "created_at",
        ]

    def get_stage_summary(self, obj: SharedCandidateRecord) -> dict:
        from apps.aptitude.models import TestAttempt
        from apps.assessments.models import AssessmentAttempt
        from apps.candidates.models import ScreeningResult
        from apps.interviews.models import Interview

        screening = ScreeningResult.objects.filter(
            company_id=obj.company_id, application_id=obj.application_id
        ).first()
        apt = (
            TestAttempt.objects.filter(
                company_id=obj.company_id, application_id=obj.application_id
            )
            .order_by("-created_at")
            .first()
        )
        r1 = (
            Interview.objects.filter(
                company_id=obj.company_id, application_id=obj.application_id
            )
            .select_related("scorecard")
            .order_by("-created_at")
            .first()
        )
        r2 = (
            AssessmentAttempt.objects.filter(
                company_id=obj.company_id, application_id=obj.application_id
            )
            .order_by("-created_at")
            .first()
        )
        sc = getattr(r1, "scorecard", None) if r1 else None
        return {
            "screening_score": float(screening.match_score) if screening else None,
            "aptitude_score": float(apt.score_percentage) if apt else None,
            "integrity_score": float(apt.integrity_score) if apt else None,
            "round1_score": float(sc.weighted_total_score) if sc else None,
            "round2_score": float(r2.total_score) if r2 else None,
        }


class ShareCandidateCreateSerializer(serializers.Serializer):
    application_id = serializers.UUIDField()
    client_id = serializers.UUIDField(required=False, allow_null=True)
    shared_with_user_id = serializers.UUIDField(required=False, allow_null=True)
    share_note = serializers.CharField(required=False, allow_blank=True, default="")
    allow_recording_access = serializers.BooleanField(required=False, default=False)


class SharedCandidateUpdateSerializer(serializers.Serializer):
    allow_recording_access = serializers.BooleanField(required=False)
    share_note = serializers.CharField(required=False, allow_blank=True)


class ClientCandidateDecisionSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=ClientFeedback.FeedbackAction.choices)
    comment = serializers.CharField(required=False, allow_blank=True, default="")


class HireConfidenceReportSerializer(serializers.ModelSerializer):
    generated_by_name = serializers.CharField(
        source="generated_by.full_name", read_only=True, default="System"
    )
    confidence_score = serializers.FloatField()

    class Meta:
        model = HireConfidenceReport
        fields = [
            "id",
            "application_id",
            "candidate_id",
            "generated_by_name",
            "confidence_score",
            "recommendation",
            "summary",
            "stage_scores_json",
            "evidence_json",
            "model_version",
            "created_at",
        ]


class HRInterviewSerializer(serializers.ModelSerializer):
    candidate_name = serializers.CharField(source="candidate.full_name", read_only=True)
    job_title = serializers.CharField(source="job.title", read_only=True)
    application_status = serializers.CharField(source="application.status", read_only=True)
    hr_reviewer_name = serializers.CharField(
        source="hr_reviewer.full_name", read_only=True, default=""
    )
    scheduled_by_name = serializers.CharField(source="scheduled_by.full_name", read_only=True)
    decided_by_name = serializers.CharField(
        source="decided_by.full_name", read_only=True, default=""
    )

    class Meta:
        model = HRInterview
        fields = [
            "id",
            "application_id",
            "application_status",
            "candidate_id",
            "candidate_name",
            "job_id",
            "job_title",
            "hr_reviewer_id",
            "hr_reviewer_name",
            "scheduled_by_name",
            "scheduled_start_at",
            "duration_minutes",
            "meeting_provider",
            "meeting_link",
            "calendar_event_id",
            "calendar_sync_mode",
            "status",
            "final_decision",
            "decision_reason",
            "decided_by_name",
            "decided_at",
            "created_at",
        ]


class HRInterviewScheduleSerializer(serializers.Serializer):
    application_id = serializers.UUIDField()
    scheduled_start_at = serializers.DateTimeField()
    duration_minutes = serializers.IntegerField(min_value=15, max_value=120, default=30)
    meeting_provider = serializers.ChoiceField(
        choices=HRInterview.MeetingProvider.choices,
        default=HRInterview.MeetingProvider.MICROSOFT_TEAMS,
    )
    hr_reviewer_id = serializers.UUIDField(required=False, allow_null=True)


class HRFeedbackSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source="author.full_name", read_only=True)

    class Meta:
        model = HRFeedback
        fields = [
            "id",
            "application_id",
            "hr_interview_id",
            "author_name",
            "decision",
            "communication_rating",
            "culture_fit_rating",
            "compensation_alignment",
            "feedback_notes",
            "decision_reason",
            "created_at",
        ]


class HRFinalDecisionInputSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(
        choices=[
            (HRInterview.DecisionStatus.SELECTED, "Selected"),
            (HRInterview.DecisionStatus.REJECTED, "Rejected"),
            (HRInterview.DecisionStatus.ON_HOLD, "On Hold"),
        ]
    )
    feedback_notes = serializers.CharField(required=False, allow_blank=True, default="")
    decision_reason = serializers.CharField(required=False, allow_blank=True, default="")
    communication_rating = serializers.IntegerField(min_value=1, max_value=5, default=4)
    culture_fit_rating = serializers.IntegerField(min_value=1, max_value=5, default=4)
    compensation_alignment = serializers.CharField(
        required=False, allow_blank=True, max_length=240, default=""
    )
    hr_interview_id = serializers.UUIDField(required=False, allow_null=True)


class HRApplicationQueueItemSerializer(serializers.Serializer):
    application_id = serializers.UUIDField()
    candidate_id = serializers.UUIDField()
    candidate_name = serializers.CharField()
    candidate_role = serializers.CharField(allow_blank=True)
    job_id = serializers.UUIDField()
    job_title = serializers.CharField()
    is_agency_job = serializers.BooleanField()
    status = serializers.CharField()
    screening_score = serializers.FloatField(allow_null=True)
    round1_score = serializers.FloatField(allow_null=True)
    round2_score = serializers.FloatField(allow_null=True)
    client_share_status = serializers.CharField(allow_null=True)
    confidence_score = serializers.FloatField(allow_null=True)
    recommendation = serializers.CharField(allow_null=True)
    latest_hr_decision = serializers.CharField(allow_null=True)
    updated_at = serializers.DateTimeField()
