"""DRF serializers & OpenAPI contracts for M7 Offer Letters & Onboarding."""

from __future__ import annotations

from rest_framework import serializers

from apps.offers.models import (
    OfferLetter,
    OfferOTPChallenge,
    OfferTemplate,
    OnboardingDocument,
    OnboardingRecord,
)


class OfferTemplateSerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(
        source="created_by.full_name", read_only=True, default="System"
    )

    class Meta:
        model = OfferTemplate
        fields = [
            "id",
            "name",
            "designation",
            "html_body",
            "terms_and_conditions",
            "default_probation_months",
            "is_default",
            "is_active",
            "created_by_name",
            "created_at",
        ]


class OfferTemplateCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=160)
    designation = serializers.CharField(
        max_length=160, required=False, allow_blank=True, default=""
    )
    html_body = serializers.CharField()
    terms_and_conditions = serializers.CharField()
    default_probation_months = serializers.IntegerField(min_value=0, max_value=24, default=6)
    is_default = serializers.BooleanField(required=False, default=False)


class OfferLetterStaffSerializer(serializers.ModelSerializer):
    candidate_id = serializers.UUIDField(read_only=True)
    candidate_name = serializers.CharField(source="candidate.full_name", read_only=True)
    candidate_email = serializers.EmailField(source="candidate.email", read_only=True)
    job_id = serializers.UUIDField(read_only=True)
    job_title = serializers.CharField(source="job.title", read_only=True)
    application_status = serializers.CharField(source="application.status", read_only=True)
    created_by_name = serializers.CharField(source="created_by.full_name", read_only=True)
    approved_by_name = serializers.CharField(
        source="approved_by.full_name", read_only=True, default=""
    )
    ctc_breakup = serializers.SerializerMethodField()

    class Meta:
        model = OfferLetter
        fields = [
            "id",
            "application_id",
            "application_status",
            "candidate_id",
            "candidate_name",
            "candidate_email",
            "job_id",
            "job_title",
            "template_id",
            "status",
            "designation",
            "work_location",
            "joining_date",
            "probation_months",
            "validity_days",
            "expires_at",
            "annual_ctc_inr",
            "ctc_breakup",
            "terms_and_conditions",
            "rendered_html",
            "pdf_render_mode",
            "has_pdf",
            "created_by_name",
            "approved_by_name",
            "approved_at",
            "sent_at",
            "day5_reminder_sent_at",
            "responded_at",
            "accepted_at",
            "accepted_ip",
            "decline_reason",
            "created_at",
        ]

    has_pdf = serializers.SerializerMethodField()

    def get_has_pdf(self, obj: OfferLetter) -> bool:
        return bool(obj.pdf_file_path)

    def get_ctc_breakup(self, obj: OfferLetter) -> dict[str, int]:
        return obj.get_ctc_breakup()


class OfferLetterCandidateSerializer(serializers.ModelSerializer):
    company_name = serializers.CharField(source="company.name", read_only=True)
    job_title = serializers.CharField(source="job.title", read_only=True)
    ctc_breakup = serializers.SerializerMethodField()
    has_pdf = serializers.SerializerMethodField()

    class Meta:
        model = OfferLetter
        fields = [
            "id",
            "company_name",
            "application_id",
            "job_title",
            "status",
            "designation",
            "work_location",
            "joining_date",
            "probation_months",
            "validity_days",
            "expires_at",
            "annual_ctc_inr",
            "ctc_breakup",
            "terms_and_conditions",
            "rendered_html",
            "has_pdf",
            "sent_at",
            "responded_at",
            "accepted_at",
            "decline_reason",
            "created_at",
        ]

    def get_has_pdf(self, obj: OfferLetter) -> bool:
        return bool(obj.pdf_file_path)

    def get_ctc_breakup(self, obj: OfferLetter) -> dict[str, int]:
        return obj.get_ctc_breakup()


class OfferClientSummarySerializer(serializers.ModelSerializer):
    """Read-only agency client view omitting encrypted salary breakup & personal IP metadata."""

    candidate_name = serializers.CharField(source="candidate.full_name", read_only=True)
    job_title = serializers.CharField(source="job.title", read_only=True)
    joining_status = serializers.SerializerMethodField()

    class Meta:
        model = OfferLetter
        fields = [
            "id",
            "application_id",
            "candidate_name",
            "job_title",
            "designation",
            "joining_date",
            "status",
            "joining_status",
            "sent_at",
            "responded_at",
            "created_at",
        ]

    def get_joining_status(self, obj: OfferLetter) -> str | None:
        rec = getattr(obj, "onboarding_record", None)
        return rec.joining_status if rec else None


class OfferCreateSerializer(serializers.Serializer):
    application_id = serializers.UUIDField()
    template_id = serializers.UUIDField(required=False, allow_null=True)
    designation = serializers.CharField(max_length=160)
    work_location = serializers.CharField(max_length=160)
    joining_date = serializers.DateField()
    annual_ctc_inr = serializers.IntegerField(min_value=100000)
    ctc_breakup = serializers.DictField(
        child=serializers.IntegerField(min_value=0),
        required=False,
    )
    probation_months = serializers.IntegerField(min_value=0, max_value=24, default=6)
    validity_days = serializers.IntegerField(min_value=1, max_value=60, required=False)
    terms_and_conditions = serializers.CharField(required=False, allow_blank=True, default="")


class OfferUpdateSerializer(serializers.Serializer):
    designation = serializers.CharField(max_length=160, required=False)
    work_location = serializers.CharField(max_length=160, required=False)
    joining_date = serializers.DateField(required=False)
    annual_ctc_inr = serializers.IntegerField(min_value=100000, required=False)
    ctc_breakup = serializers.DictField(
        child=serializers.IntegerField(min_value=0),
        required=False,
    )
    probation_months = serializers.IntegerField(min_value=0, max_value=24, required=False)
    validity_days = serializers.IntegerField(min_value=1, max_value=60, required=False)
    terms_and_conditions = serializers.CharField(required=False)


class OfferApproveSerializer(serializers.Serializer):
    send_immediately = serializers.BooleanField(required=False, default=True)


class OfferOTPRequestSerializer(serializers.Serializer):
    action_intended = serializers.ChoiceField(
        choices=OfferOTPChallenge.IntendedAction.choices,
        default=OfferOTPChallenge.IntendedAction.ACCEPT,
    )


class OfferRespondSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=OfferOTPChallenge.IntendedAction.choices)
    otp = serializers.CharField(max_length=12)
    decline_reason = serializers.CharField(required=False, allow_blank=True, default="")


class OnboardingDocumentSerializer(serializers.ModelSerializer):
    doc_type_label = serializers.CharField(source="get_doc_type_display", read_only=True)
    verified_by_name = serializers.CharField(
        source="verified_by.full_name", read_only=True, default=""
    )
    has_file = serializers.SerializerMethodField()

    class Meta:
        model = OnboardingDocument
        fields = [
            "id",
            "offer_id",
            "application_id",
            "doc_type",
            "doc_type_label",
            "original_filename",
            "content_type",
            "size_bytes",
            "storage_mode",
            "masked_reference",
            "status",
            "verification_reason",
            "verified_by_name",
            "verified_at",
            "uploaded_at",
            "reupload_count",
            "has_file",
        ]

    def get_has_file(self, obj: OnboardingDocument) -> bool:
        return bool(obj.file_path)


class OnboardingDocUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    sensitive_reference = serializers.CharField(
        max_length=120, required=False, allow_blank=True, default=""
    )


class OnboardingDocReviewSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=[("verified", "Verified"), ("rejected", "Rejected")])
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class OnboardingRecordSerializer(serializers.ModelSerializer):
    candidate_id = serializers.UUIDField(read_only=True)
    candidate_name = serializers.CharField(source="candidate.full_name", read_only=True)
    candidate_email = serializers.EmailField(source="candidate.email", read_only=True)
    job_id = serializers.UUIDField(source="application.job_id", read_only=True)
    job_title = serializers.CharField(source="application.job.title", read_only=True)
    designation = serializers.CharField(source="offer.designation", read_only=True)
    application_status = serializers.CharField(source="application.status", read_only=True)
    confirmed_by_name = serializers.CharField(
        source="confirmed_by.full_name", read_only=True, default=""
    )
    documents = serializers.SerializerMethodField()

    class Meta:
        model = OnboardingRecord
        fields = [
            "id",
            "application_id",
            "application_status",
            "candidate_id",
            "candidate_name",
            "candidate_email",
            "job_id",
            "job_title",
            "offer_id",
            "designation",
            "expected_joining_date",
            "joining_status",
            "reminder_count",
            "last_reminder_at",
            "joined_at",
            "notes",
            "confirmed_by_name",
            "next_best_candidate_id",
            "documents",
            "created_at",
        ]

    def get_documents(self, obj: OnboardingRecord) -> list[dict]:
        docs = OnboardingDocument.objects.filter(
            company_id=obj.company_id,
            offer_id=obj.offer_id,
        ).select_related("verified_by")
        return OnboardingDocumentSerializer(docs, many=True).data


class ConfirmJoiningSerializer(serializers.Serializer):
    joining_status = serializers.ChoiceField(
        choices=[("joined", "Joined"), ("not_joined", "Not Joined")]
    )
    notes = serializers.CharField(required=False, allow_blank=True, default="")
