"""Serializers for Jobs, Rounds, Sources, Career Pages, Applications, and Email Ingestion."""

from __future__ import annotations

from rest_framework import serializers

from apps.core.crypto import normalize_indian_phone
from apps.jobs.models import (
    Application,
    ApplicationStatus,
    ApplicationStatusHistory,
    EmailIngestionRecord,
    Job,
    JobRound,
    JobSource,
    JobStatus,
    JobStatusHistory,
)


class JobRoundSerializer(serializers.ModelSerializer):
    class Meta:
        model = JobRound
        fields = [
            "id",
            "round_number",
            "round_type",
            "name",
            "pass_mark",
            "duration_minutes",
            "is_required",
        ]
        read_only_fields = ["id"]


class JobStatusHistorySerializer(serializers.ModelSerializer):
    changed_by_email = serializers.SerializerMethodField()

    class Meta:
        model = JobStatusHistory
        fields = ["id", "from_status", "to_status", "changed_by_email", "reason", "created_at"]

    def get_changed_by_email(self, obj: JobStatusHistory) -> str:
        return obj.changed_by.email if obj.changed_by_id else ""


class JobSerializer(serializers.ModelSerializer):
    rounds = JobRoundSerializer(many=True, read_only=True)
    status_history = JobStatusHistorySerializer(many=True, read_only=True)
    created_by_email = serializers.CharField(source="created_by.email", read_only=True)
    approved_by_email = serializers.SerializerMethodField()
    applications_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Job
        fields = [
            "id",
            "title",
            "slug",
            "department",
            "description",
            "skills_json",
            "min_experience_years",
            "max_experience_years",
            "qualification",
            "salary_min_inr",
            "salary_max_inr",
            "location",
            "openings_count",
            "is_agency_job",
            "blind_screening_enabled",
            "screening_weights_json",
            "screening_cutoff_score",
            "status",
            "publish_to_career_page",
            "publish_to_job_feeds",
            "publish_to_whatsapp",
            "created_by_email",
            "approved_by_email",
            "approved_at",
            "published_at",
            "applications_count",
            "rounds",
            "status_history",
            "created_at",
            "updated_at",
        ]

    def get_approved_by_email(self, obj: Job) -> str:
        return obj.approved_by.email if obj.approved_by_id else ""


class JobRoundInputSerializer(serializers.Serializer):
    round_number = serializers.IntegerField(min_value=1, max_value=20, required=False)
    round_type = serializers.ChoiceField(choices=JobRound._meta.get_field("round_type").choices)
    name = serializers.CharField(max_length=120)
    pass_mark = serializers.IntegerField(min_value=0, max_value=100, default=60)
    duration_minutes = serializers.IntegerField(min_value=0, max_value=360, default=30)
    is_required = serializers.BooleanField(default=True)


class JobCreateUpdateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    department = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    description = serializers.CharField()
    skills_json = serializers.ListField(
        child=serializers.CharField(max_length=80),
        required=False,
        default=list,
    )
    min_experience_years = serializers.IntegerField(min_value=0, max_value=50, default=0)
    max_experience_years = serializers.IntegerField(min_value=0, max_value=50, default=5)
    qualification = serializers.CharField(
        max_length=200,
        required=False,
        allow_blank=True,
        default="",
    )
    salary_min_inr = serializers.IntegerField(min_value=0, default=0)
    salary_max_inr = serializers.IntegerField(min_value=0, default=0)
    location = serializers.CharField(max_length=160)
    openings_count = serializers.IntegerField(min_value=1, max_value=500, default=1)
    is_agency_job = serializers.BooleanField(default=False)
    blind_screening_enabled = serializers.BooleanField(default=False)
    screening_weights_json = serializers.DictField(
        child=serializers.IntegerField(min_value=0, max_value=100),
        required=False,
    )
    screening_cutoff_score = serializers.IntegerField(min_value=0, max_value=100, default=60)
    publish_to_career_page = serializers.BooleanField(default=True)
    publish_to_job_feeds = serializers.BooleanField(default=True)
    publish_to_whatsapp = serializers.BooleanField(default=False)
    rounds = JobRoundInputSerializer(many=True, required=False)

    def validate(self, attrs: dict) -> dict:
        min_exp = attrs.get("min_experience_years", 0)
        max_exp = attrs.get("max_experience_years", 5)
        if max_exp < min_exp:
            raise serializers.ValidationError(
                {"max_experience_years": "Must be >= min_experience_years."}
            )
        min_sal = attrs.get("salary_min_inr", 0)
        max_sal = attrs.get("salary_max_inr", 0)
        if max_sal and max_sal < min_sal:
            raise serializers.ValidationError(
                {"salary_max_inr": "Maximum annual INR CTC must be >= minimum CTC."}
            )
        weights = attrs.get("screening_weights_json")
        if weights is not None:
            req = {"skills", "experience", "projects", "qualification", "other_requirements"}
            if set(weights.keys()) != req or sum(weights.values()) != 100:
                raise serializers.ValidationError(
                    {
                        "screening_weights_json": (
                            "Weights must include skills, experience, projects, qualification, "
                            "other_requirements and sum to 100."
                        )
                    }
                )
        return attrs


class JobTransitionSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=JobStatus.choices)
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class JobApproveSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, default="Approved")


class JobSourceSerializer(serializers.ModelSerializer):
    class Meta:
        model = JobSource
        fields = ["id", "code", "name", "source_type", "cost_amount_inr", "is_active", "created_at"]
        read_only_fields = ["id", "created_at"]


class PublicJobSerializer(serializers.ModelSerializer):
    company_name = serializers.CharField(source="company.name", read_only=True)
    company_slug = serializers.CharField(source="company.slug", read_only=True)
    rounds = JobRoundSerializer(many=True, read_only=True)

    class Meta:
        model = Job
        fields = [
            "id",
            "title",
            "slug",
            "department",
            "description",
            "skills_json",
            "min_experience_years",
            "max_experience_years",
            "qualification",
            "salary_min_inr",
            "salary_max_inr",
            "location",
            "openings_count",
            "published_at",
            "company_name",
            "company_slug",
            "rounds",
        ]


class ApplicationStatusHistorySerializer(serializers.ModelSerializer):
    changed_by_email = serializers.SerializerMethodField()

    class Meta:
        model = ApplicationStatusHistory
        fields = ["id", "from_status", "to_status", "changed_by_email", "reason", "created_at"]

    def get_changed_by_email(self, obj: ApplicationStatusHistory) -> str:
        return obj.changed_by.email if obj.changed_by_id else ""


class ApplicationSerializer(serializers.ModelSerializer):
    job_id = serializers.UUIDField(read_only=True)
    job_title = serializers.CharField(source="job.title", read_only=True)
    job_slug = serializers.CharField(source="job.slug", read_only=True)
    candidate_id = serializers.UUIDField(read_only=True)
    candidate_name = serializers.SerializerMethodField()
    candidate_email = serializers.SerializerMethodField()
    candidate_phone_masked = serializers.SerializerMethodField()
    blind_redacted = serializers.SerializerMethodField()
    source_code = serializers.SerializerMethodField()
    has_cv = serializers.SerializerMethodField()
    screening_score = serializers.SerializerMethodField()
    screening_outcome = serializers.SerializerMethodField()
    fake_cv_flagged = serializers.SerializerMethodField()
    status_history = ApplicationStatusHistorySerializer(many=True, read_only=True)

    class Meta:
        model = Application
        fields = [
            "id",
            "job_id",
            "job_title",
            "job_slug",
            "candidate_id",
            "candidate_name",
            "candidate_email",
            "candidate_phone_masked",
            "blind_redacted",
            "source_code",
            "status",
            "duplicate_detected",
            "duplicate_match_reason",
            "referral_name",
            "notes",
            "has_cv",
            "cv_original_filename",
            "cv_size_bytes",
            "consent_accepted",
            "screening_score",
            "screening_outcome",
            "fake_cv_flagged",
            "status_history",
            "created_at",
            "updated_at",
        ]

    def _is_blind(self, obj: Application) -> bool:
        from apps.candidates.serializers import is_blind_redacted_application

        return is_blind_redacted_application(obj)

    def get_blind_redacted(self, obj: Application) -> bool:
        return self._is_blind(obj)

    def get_candidate_name(self, obj: Application) -> str:
        if self._is_blind(obj):
            return f"Candidate #{str(obj.candidate_id)[:6].upper()}"
        return obj.candidate.full_name

    def get_candidate_email(self, obj: Application) -> str:
        if self._is_blind(obj):
            return "redacted@blind-mode.invalid"
        return obj.candidate.email

    def get_candidate_phone_masked(self, obj: Application) -> str:
        if self._is_blind(obj):
            return "+91**********"
        return obj.candidate.get_phone_masked()

    def get_source_code(self, obj: Application) -> str:
        return obj.source.code if obj.source_id else ""

    def get_has_cv(self, obj: Application) -> bool:
        return bool(obj.cv_file_path)

    def get_screening_score(self, obj: Application) -> float | None:
        res = getattr(obj, "screening_result", None)
        return res.match_score if res is not None else None

    def get_screening_outcome(self, obj: Application) -> str | None:
        res = getattr(obj, "screening_result", None)
        return res.final_outcome if res is not None else None

    def get_fake_cv_flagged(self, obj: Application) -> bool:
        res = getattr(obj, "screening_result", None)
        return bool(res.fake_cv_flagged) if res is not None else False


class PublicApplicationCreateSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=160)
    email = serializers.EmailField()
    phone = serializers.CharField(max_length=32)
    source_code = serializers.CharField(max_length=40, required=False, default="career_page")
    referral_name = serializers.CharField(
        max_length=160,
        required=False,
        allow_blank=True,
        default="",
    )
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    consent_accepted = serializers.BooleanField()
    cv_file = serializers.FileField(required=False, allow_null=True)
    password = serializers.CharField(
        required=False,
        allow_blank=True,
        min_length=10,
        write_only=True,
    )

    def validate_phone(self, value: str) -> str:
        try:
            return normalize_indian_phone(value)
        except Exception as exc:  # noqa: BLE001
            raise serializers.ValidationError(str(exc)) from exc

    def validate_consent_accepted(self, value: bool) -> bool:
        if not value:
            raise serializers.ValidationError(
                "DPDP data processing consent is mandatory to submit an application."
            )
        return value


class StaffReferralCreateSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=160)
    email = serializers.EmailField()
    phone = serializers.CharField(max_length=32)
    referral_name = serializers.CharField(max_length=160, required=False, allow_blank=True)
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    cv_file = serializers.FileField(required=False, allow_null=True)

    def validate_phone(self, value: str) -> str:
        try:
            return normalize_indian_phone(value)
        except Exception as exc:  # noqa: BLE001
            raise serializers.ValidationError(str(exc)) from exc


class ApplicationStatusUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=ApplicationStatus.choices)
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class EmailIngestionRequestSerializer(serializers.Serializer):
    message_id = serializers.CharField(max_length=255)
    sender_email = serializers.EmailField()
    sender_name = serializers.CharField(
        max_length=160, required=False, allow_blank=True, default=""
    )
    subject = serializers.CharField(max_length=255)
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True, default="")
    job_slug = serializers.SlugField(required=False, allow_blank=True, default="")
    cv_file = serializers.FileField(required=False, allow_null=True)


class EmailIngestionRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = EmailIngestionRecord
        fields = [
            "id",
            "message_id",
            "sender_email",
            "subject",
            "job_id",
            "application_id",
            "status",
            "error_message",
            "created_at",
        ]
