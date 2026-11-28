"""Serializers for Candidates, Skills, Talent Pool, Screening Cards & Blind Redaction."""

from __future__ import annotations

import re

from rest_framework import serializers

from apps.candidates.models import (
    Candidate,
    CandidateSkill,
    ScreeningOutcome,
    ScreeningResult,
    TalentPoolEntry,
)

UNMASKED_POST_SHORTLIST_STATUSES: frozenset[str] = frozenset(
    {
        "shortlisted",
        "aptitude_invited",
        "aptitude_passed",
        "round_1_scheduled",
        "round_1_passed",
        "round_2_passed",
        "client_approved",
        "hr_interview",
        "selected",
        "offer_sent",
        "offer_accepted",
        "joined",
    }
)


def is_blind_redacted_application(application) -> bool:
    """Return True when Job Blind Mode must hide identity/college until shortlisted."""
    if not application or not application.job.blind_screening_enabled:
        return False
    screening = getattr(application, "screening_result", None)
    if screening is not None and screening.final_outcome == ScreeningOutcome.SHORTLISTED:
        return False
    if application.status in UNMASKED_POST_SHORTLIST_STATUSES:
        return False
    return True


def is_blind_redacted_candidate(candidate: Candidate) -> bool:
    """Redact college details in candidate directory/detail if blind-mode unshortlisted."""
    apps = getattr(candidate, "applications", None)
    if apps is None:
        return False
    prefetched_or_qs = apps.all()
    has_blind = False
    for app in prefetched_or_qs:
        if app.job.blind_screening_enabled and is_blind_redacted_application(app):
            has_blind = True
            break
    return has_blind


class CandidateSkillSerializer(serializers.ModelSerializer):
    class Meta:
        model = CandidateSkill
        fields = [
            "id",
            "name",
            "normalized_name",
            "proficiency",
            "years_experience",
            "source",
            "is_verified",
        ]
        read_only_fields = ["id", "normalized_name"]


class TalentPoolEntrySerializer(serializers.ModelSerializer):
    added_by_email = serializers.SerializerMethodField()

    class Meta:
        model = TalentPoolEntry
        fields = [
            "id",
            "candidate_id",
            "category",
            "tags_json",
            "notes",
            "is_active",
            "added_by_email",
            "created_at",
        ]

    def get_added_by_email(self, obj: TalentPoolEntry) -> str:
        return obj.added_by.email if obj.added_by_id else ""


class TalentPoolUpsertSerializer(serializers.Serializer):
    category = serializers.CharField(max_length=100, required=False, default="General Bench")
    tags_json = serializers.ListField(
        child=serializers.CharField(max_length=50),
        required=False,
        default=list,
    )
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class CandidateApplicationSummarySerializer(serializers.Serializer):
    id = serializers.UUIDField()
    job_id = serializers.UUIDField()
    job_title = serializers.CharField(source="job.title")
    status = serializers.CharField()
    duplicate_detected = serializers.BooleanField()
    duplicate_match_reason = serializers.CharField()
    source_code = serializers.SerializerMethodField()
    screening_score = serializers.SerializerMethodField()
    screening_outcome = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField()

    def get_source_code(self, obj) -> str:
        return obj.source.code if obj.source_id else ""

    def get_screening_score(self, obj) -> float | None:
        res = getattr(obj, "screening_result", None)
        return res.match_score if res is not None else None

    def get_screening_outcome(self, obj) -> str | None:
        res = getattr(obj, "screening_result", None)
        return res.final_outcome if res is not None else None


class CandidateListSerializer(serializers.ModelSerializer):
    phone_masked = serializers.SerializerMethodField()
    applications_count = serializers.IntegerField(read_only=True, default=0)
    skills = serializers.SerializerMethodField()
    blind_redacted = serializers.SerializerMethodField()
    full_name = serializers.SerializerMethodField()
    email = serializers.SerializerMethodField()

    class Meta:
        model = Candidate
        fields = [
            "id",
            "full_name",
            "email",
            "phone_masked",
            "primary_source_code",
            "location",
            "total_experience_years",
            "current_role",
            "highest_qualification",
            "is_talent_pool",
            "skills",
            "applications_count",
            "blind_redacted",
            "created_at",
        ]

    def get_blind_redacted(self, obj: Candidate) -> bool:
        return is_blind_redacted_candidate(obj)

    def get_full_name(self, obj: Candidate) -> str:
        if is_blind_redacted_candidate(obj):
            return f"Candidate #{str(obj.id)[:6].upper()}"
        return obj.full_name

    def get_email(self, obj: Candidate) -> str:
        if is_blind_redacted_candidate(obj):
            return "redacted@blind-mode.invalid"
        return obj.email

    def get_phone_masked(self, obj: Candidate) -> str:
        if is_blind_redacted_candidate(obj):
            return "+91**********"
        return obj.get_phone_masked()

    def get_skills(self, obj: Candidate) -> list[str]:
        return [s.name for s in obj.skills.all()]


class CandidateDetailSerializer(serializers.ModelSerializer):
    phone_masked = serializers.SerializerMethodField()
    full_name = serializers.SerializerMethodField()
    email = serializers.SerializerMethodField()
    college_name = serializers.SerializerMethodField()
    blind_redacted = serializers.SerializerMethodField()
    skills = CandidateSkillSerializer(many=True, read_only=True)
    talent_pool_entries = TalentPoolEntrySerializer(many=True, read_only=True)
    applications = CandidateApplicationSummarySerializer(many=True, read_only=True)

    class Meta:
        model = Candidate
        fields = [
            "id",
            "full_name",
            "email",
            "phone_masked",
            "primary_source_code",
            "location",
            "total_experience_years",
            "current_role",
            "current_company",
            "highest_qualification",
            "college_name",
            "expected_ctc_inr",
            "notice_period_days",
            "availability",
            "summary",
            "projects_json",
            "work_history_json",
            "parsed_cv_source",
            "parsed_cv_at",
            "is_talent_pool",
            "blind_redacted",
            "skills",
            "talent_pool_entries",
            "applications",
            "created_at",
            "updated_at",
        ]

    def get_blind_redacted(self, obj: Candidate) -> bool:
        return is_blind_redacted_candidate(obj)

    def get_full_name(self, obj: Candidate) -> str:
        if is_blind_redacted_candidate(obj):
            return f"Candidate #{str(obj.id)[:6].upper()}"
        return obj.full_name

    def get_email(self, obj: Candidate) -> str:
        if is_blind_redacted_candidate(obj):
            return "redacted@blind-mode.invalid"
        return obj.email

    def get_college_name(self, obj: Candidate) -> str:
        if is_blind_redacted_candidate(obj):
            return "[Redacted in Blind Mode]"
        return obj.college_name

    def get_phone_masked(self, obj: Candidate) -> str:
        if is_blind_redacted_candidate(obj):
            return "+91**********"
        return obj.get_phone_masked()


class CandidateProfileUpdateSerializer(serializers.Serializer):
    location = serializers.CharField(max_length=160, required=False, allow_blank=True)
    total_experience_years = serializers.FloatField(min_value=0.0, max_value=50.0, required=False)
    current_role = serializers.CharField(max_length=160, required=False, allow_blank=True)
    current_company = serializers.CharField(max_length=160, required=False, allow_blank=True)
    highest_qualification = serializers.CharField(max_length=200, required=False, allow_blank=True)
    expected_ctc_inr = serializers.IntegerField(min_value=0, required=False, allow_null=True)
    notice_period_days = serializers.IntegerField(
        min_value=0, max_value=365, required=False, allow_null=True
    )
    availability = serializers.CharField(max_length=160, required=False, allow_blank=True)
    summary = serializers.CharField(required=False, allow_blank=True)
    skills = serializers.ListField(
        child=serializers.CharField(max_length=80),
        required=False,
    )


class ScreeningResultSerializer(serializers.ModelSerializer):
    job_id = serializers.UUIDField(read_only=True)
    job_title = serializers.CharField(source="job.title", read_only=True)
    blind_screening_enabled = serializers.BooleanField(
        source="job.blind_screening_enabled",
        read_only=True,
    )
    blind_redacted = serializers.SerializerMethodField()
    application_id = serializers.UUIDField(read_only=True)
    application_status = serializers.CharField(source="application.status", read_only=True)
    candidate_id = serializers.UUIDField(read_only=True)
    candidate_name = serializers.SerializerMethodField()
    candidate_email = serializers.SerializerMethodField()
    candidate_phone_masked = serializers.SerializerMethodField()
    college_name = serializers.SerializerMethodField()
    candidate_experience_years = serializers.FloatField(
        source="candidate.total_experience_years",
        read_only=True,
    )
    candidate_qualification = serializers.CharField(
        source="candidate.highest_qualification",
        read_only=True,
    )
    overridden_by_email = serializers.SerializerMethodField()
    evidence_lines_json = serializers.SerializerMethodField()

    class Meta:
        model = ScreeningResult
        fields = [
            "id",
            "job_id",
            "job_title",
            "blind_screening_enabled",
            "blind_redacted",
            "application_id",
            "application_status",
            "candidate_id",
            "candidate_name",
            "candidate_email",
            "candidate_phone_masked",
            "college_name",
            "candidate_experience_years",
            "candidate_qualification",
            "model_version",
            "match_score",
            "component_scores_json",
            "matched_skills_json",
            "missing_skills_json",
            "experience_gap_years",
            "evidence_lines_json",
            "reason_summary",
            "recommended_outcome",
            "final_outcome",
            "fake_cv_flagged",
            "fake_cv_flags_json",
            "similarity_score",
            "similarity_matched_application_id",
            "overridden_by_email",
            "override_reason",
            "overridden_at",
            "screened_at",
        ]

    def get_blind_redacted(self, obj: ScreeningResult) -> bool:
        return is_blind_redacted_application(obj.application)

    def get_candidate_name(self, obj: ScreeningResult) -> str:
        if is_blind_redacted_application(obj.application):
            return f"Candidate #{str(obj.candidate_id)[:6].upper()}"
        return obj.candidate.full_name

    def get_candidate_email(self, obj: ScreeningResult) -> str:
        if is_blind_redacted_application(obj.application):
            return "redacted@blind-mode.invalid"
        return obj.candidate.email

    def get_candidate_phone_masked(self, obj: ScreeningResult) -> str:
        if is_blind_redacted_application(obj.application):
            return "+91**********"
        return obj.candidate.get_phone_masked()

    def get_college_name(self, obj: ScreeningResult) -> str:
        if is_blind_redacted_application(obj.application):
            return "[Redacted in Blind Mode]"
        return obj.candidate.college_name

    def get_overridden_by_email(self, obj: ScreeningResult) -> str:
        return obj.overridden_by.email if obj.overridden_by_id else ""

    def get_evidence_lines_json(self, obj: ScreeningResult) -> list[dict]:
        lines = list(obj.evidence_lines_json or [])
        if not is_blind_redacted_application(obj.application):
            return lines

        tokens_to_hide = [
            tok for tok in re.findall(r"[A-Za-z0-9]{3,}", obj.candidate.full_name or "")
        ]
        if obj.candidate.email:
            tokens_to_hide.append(obj.candidate.email)
        college = (obj.candidate.college_name or "").strip()

        redacted: list[dict] = []
        for item in lines:
            txt = str(item.get("text", ""))
            if college and college.lower() in txt.lower():
                txt = "[Redacted in Blind Mode]"
            elif re.search(r"\b(college|university|institute)\b", txt, flags=re.IGNORECASE):
                txt = "[Redacted in Blind Mode]"
            else:
                for tok in tokens_to_hide:
                    txt = re.sub(
                        rf"\b{re.escape(tok)}\b",
                        "[Redacted]",
                        txt,
                        flags=re.IGNORECASE,
                    )
            redacted.append({"line_no": item.get("line_no"), "text": txt})
        return redacted


class ScreeningOverrideSerializer(serializers.Serializer):
    target_outcome = serializers.ChoiceField(choices=ScreeningOutcome.choices)
    reason = serializers.CharField(min_length=3, max_length=2000)

    def validate_reason(self, value: str) -> str:
        cleaned = (value or "").strip()
        if not cleaned:
            raise serializers.ValidationError(
                "A written reason is required to override a screening decision."
            )
        return cleaned
