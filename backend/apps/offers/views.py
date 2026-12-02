"""REST API views for M7 Offers, WeasyPrint PDF, Email OTP Acceptance & Onboarding."""

from __future__ import annotations

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.jobs.models import Application, Job
from apps.offers.models import (
    OfferLetter,
    OfferStatus,
    OfferTemplate,
    OnboardingDocument,
    OnboardingRecord,
)
from apps.offers.pdf import render_offer_letter_pdf
from apps.offers.serializers import (
    ConfirmJoiningSerializer,
    OfferApproveSerializer,
    OfferClientSummarySerializer,
    OfferCreateSerializer,
    OfferLetterCandidateSerializer,
    OfferLetterStaffSerializer,
    OfferOTPRequestSerializer,
    OfferRespondSerializer,
    OfferTemplateCreateSerializer,
    OfferTemplateSerializer,
    OfferUpdateSerializer,
    OnboardingDocReviewSerializer,
    OnboardingDocumentSerializer,
    OnboardingDocUploadSerializer,
    OnboardingRecordSerializer,
)
from apps.offers.services import (
    approve_and_optionally_send_offer,
    confirm_joining_outcome,
    create_offer_draft,
    ensure_default_offer_template,
    issue_offer_pdf_download_token,
    issue_onboarding_doc_download_token,
    normalize_ctc_breakup,
    read_offer_pdf_bytes,
    read_onboarding_doc_bytes,
    request_offer_acceptance_otp,
    respond_to_offer_with_otp,
    review_onboarding_document,
    send_approved_offer,
    submit_offer_for_approval,
    suggest_next_best_candidates,
    upload_onboarding_document_file,
    verify_offer_pdf_download_token,
    verify_onboarding_doc_download_token,
)
from apps.offers.tasks import (
    process_offer_reminders_and_expiry_task,
    send_joining_reminders_task,
)
from apps.rbac.permissions import (
    HasDynamicRBACPermission,
    IsCandidatePortalUser,
    IsClientPortalUser,
    IsStaffPortalUser,
)
from apps.rbac.services import user_has_permission
from apps.tenants.models import Company
from apps.tenants.services import record_audit_event


class HasAnyDynamicRBACPermission(BasePermission):
    """Allow staff access if user has ANY live DB permission in `permission_options_map`."""

    message = "You do not have the required role permission for this action."

    def has_permission(self, request, view) -> bool:
        if not IsStaffPortalUser().has_permission(request, view):
            return False
        options_map = getattr(view, "permission_options_map", {})
        candidates = options_map.get(request.method, ())
        for code in candidates:
            scope = user_has_permission(request.user, code)
            if scope:
                request.rbac_scope = scope
                return True
        return False


def _scoped_offers_queryset(request):
    qs = (
        OfferLetter.objects.filter(company_id=request.user.company_id)
        .select_related("application", "candidate", "job", "template", "created_by", "approved_by")
        .order_by("-created_at")
    )
    scope = getattr(request, "rbac_scope", "all")
    if scope == "own":
        qs = qs.filter(Q(created_by=request.user) | Q(job__created_by=request.user))
    elif scope == "assigned":
        qs = qs.none()
    elif scope == "team" and request.user.department:
        qs = qs.filter(job__created_by__department=request.user.department)
    return qs


def _scoped_onboarding_queryset(request):
    qs = (
        OnboardingRecord.objects.filter(company_id=request.user.company_id)
        .select_related("application", "application__job", "candidate", "offer", "confirmed_by")
        .order_by("-created_at")
    )
    scope = getattr(request, "rbac_scope", "all")
    if scope == "own":
        qs = qs.filter(
            Q(offer__created_by=request.user) | Q(application__job__created_by=request.user)
        )
    elif scope == "assigned":
        qs = qs.none()
    elif scope == "team" and request.user.department:
        qs = qs.filter(application__job__created_by__department=request.user.department)
    return qs


class OfferTemplateListCreateView(APIView):
    """List or create company-scoped offer letter templates."""

    permission_classes = [HasAnyDynamicRBACPermission]
    permission_options_map = {
        "GET": ("offers.read", "offers.create"),
        "POST": ("offers.create",),
    }

    @extend_schema(
        tags=["Offers & Onboarding"],
        summary="List company offer letter templates",
        responses={200: OfferTemplateSerializer(many=True)},
    )
    def get(self, request):
        company = get_object_or_404(Company, id=request.user.company_id)
        ensure_default_offer_template(company, created_by=request.user)
        qs = OfferTemplate.objects.filter(company=company, is_active=True).select_related(
            "created_by"
        )
        return Response(OfferTemplateSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Offers & Onboarding"],
        summary="Create a reusable offer letter template",
        request=OfferTemplateCreateSerializer,
        responses={201: OfferTemplateSerializer},
    )
    def post(self, request):
        company = get_object_or_404(Company, id=request.user.company_id)
        serializer = OfferTemplateCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        tpl = OfferTemplate.objects.create(
            company=company,
            created_by=request.user,
            name=data["name"].strip(),
            designation=data.get("designation", "").strip(),
            html_body=data["html_body"],
            terms_and_conditions=data["terms_and_conditions"],
            default_probation_months=data["default_probation_months"],
            is_default=data.get("is_default", False),
        )
        return Response(OfferTemplateSerializer(tpl).data, status=status.HTTP_201_CREATED)


class OfferListCreateView(APIView):
    """List offers (read/create scoped) or draft a new offer with annual INR CTC breakup."""

    permission_classes = [HasAnyDynamicRBACPermission]
    permission_options_map = {
        "GET": ("offers.read", "offers.create"),
        "POST": ("offers.create",),
    }

    @extend_schema(
        tags=["Offers & Onboarding"],
        summary="List offers within active company",
        responses={200: OfferLetterStaffSerializer(many=True)},
    )
    def get(self, request):
        offers = _scoped_offers_queryset(request)
        return Response(OfferLetterStaffSerializer(offers, many=True).data, status=status.HTTP_200_OK)  # noqa: E501

    @extend_schema(
        tags=["Offers & Onboarding"],
        summary="Create draft offer letter with encrypted annual INR CTC breakup",
        request=OfferCreateSerializer,
        responses={201: OfferLetterStaffSerializer},
    )
    def post(self, request):
        company = get_object_or_404(Company, id=request.user.company_id)
        serializer = OfferCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        app = get_object_or_404(Application, id=data["application_id"], company=company)
        try:
            offer = create_offer_draft(
                company=company,
                application=app,
                created_by=request.user,
                designation=data["designation"],
                work_location=data["work_location"],
                joining_date=data["joining_date"],
                annual_ctc_inr=data["annual_ctc_inr"],
                ctc_breakup=data.get("ctc_breakup"),
                probation_months=data["probation_months"],
                validity_days=data.get("validity_days"),
                terms_and_conditions=data.get("terms_and_conditions", ""),
                template_id=data.get("template_id"),
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(OfferLetterStaffSerializer(offer).data, status=status.HTTP_201_CREATED)


class OfferDetailView(APIView):
    """Retrieve or update a Draft / Pending offer letter before HR approval."""

    permission_classes = [HasAnyDynamicRBACPermission]
    permission_options_map = {
        "GET": ("offers.read", "offers.create"),
        "PATCH": ("offers.update",),
    }

    @extend_schema(
        tags=["Offers & Onboarding"],
        summary="Get full offer details including INR CTC breakup",
        responses={200: OfferLetterStaffSerializer},
    )
    def get(self, request, offer_id):
        offer = get_object_or_404(_scoped_offers_queryset(request), id=offer_id)
        return Response(OfferLetterStaffSerializer(offer).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Offers & Onboarding"],
        summary="Edit unapproved offer terms, joining date, or INR CTC breakup",
        request=OfferUpdateSerializer,
        responses={200: OfferLetterStaffSerializer},
    )
    def patch(self, request, offer_id):
        offer = get_object_or_404(_scoped_offers_queryset(request), id=offer_id)
        if offer.status not in {OfferStatus.DRAFT, OfferStatus.PENDING_APPROVAL}:
            return Response(
                {"detail": "Approved or sent offers cannot be modified."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = OfferUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            for field in (
                "designation",
                "work_location",
                "joining_date",
                "probation_months",
                "validity_days",
                "terms_and_conditions",
            ):
                if field in data:
                    setattr(offer, field, data[field])
            if "annual_ctc_inr" in data:
                offer.annual_ctc_inr = data["annual_ctc_inr"]
            if "ctc_breakup" in data or "annual_ctc_inr" in data:
                breakup = normalize_ctc_breakup(
                    offer.annual_ctc_inr,
                    data.get("ctc_breakup"),
                )
                offer.set_ctc_breakup(breakup)
            else:
                breakup = offer.get_ctc_breakup()
            rendered = render_offer_letter_pdf(
                company_name=offer.company.name,
                candidate_name=offer.candidate.full_name,
                designation=offer.designation,
                work_location=offer.work_location,
                joining_date_str=offer.joining_date.isoformat(),
                probation_months=offer.probation_months,
                validity_days=offer.validity_days,
                annual_ctc_inr=offer.annual_ctc_inr,
                ctc_breakup=breakup,
                terms_and_conditions=offer.terms_and_conditions,
                template_html=offer.template.html_body if offer.template else "",
            )
            offer.rendered_html = rendered.html_body
            offer.full_clean()
            offer.save()
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        record_audit_event(
            company=offer.company,
            actor_user=request.user,
            action="offer.updated",
            module="offers",
            target_type="OfferLetter",
            target_id=str(offer.id),
            request=request,
        )
        return Response(OfferLetterStaffSerializer(offer).data, status=status.HTTP_200_OK)


class OfferSubmitForApprovalView(APIView):
    """Submit a Draft offer for HR Manager approval."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "offers.create"

    @extend_schema(
        tags=["Offers & Onboarding"],
        summary="Submit draft offer for HR Manager approval",
        request=None,
        responses={200: OfferLetterStaffSerializer},
    )
    def post(self, request, offer_id):
        offer = get_object_or_404(_scoped_offers_queryset(request), id=offer_id)
        try:
            updated = submit_offer_for_approval(offer=offer, actor=request.user, request=request)
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(OfferLetterStaffSerializer(updated).data, status=status.HTTP_200_OK)


class OfferApproveView(APIView):
    """Approve offer (offers.approve required) & render WeasyPrint/fallback PDF."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "offers.approve"

    @extend_schema(
        tags=["Offers & Onboarding"],
        summary="Approve offer letter (generates PDF and optionally sends)",
        request=OfferApproveSerializer,
        responses={200: OfferLetterStaffSerializer},
    )
    def post(self, request, offer_id):
        offer = get_object_or_404(_scoped_offers_queryset(request), id=offer_id)
        serializer = OfferApproveSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        try:
            updated = approve_and_optionally_send_offer(
                offer=offer,
                approver=request.user,
                send_immediately=serializer.validated_data.get("send_immediately", True),
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(OfferLetterStaffSerializer(updated).data, status=status.HTTP_200_OK)


class OfferSendView(APIView):
    """Send an already-approved offer to the candidate (blocks unapproved offers)."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "offers.approve"

    @extend_schema(
        tags=["Offers & Onboarding"],
        summary="Send approved offer letter to candidate",
        request=None,
        responses={200: OfferLetterStaffSerializer},
    )
    def post(self, request, offer_id):
        offer = get_object_or_404(_scoped_offers_queryset(request), id=offer_id)
        try:
            updated = send_approved_offer(offer=offer, actor=request.user, request=request)
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(OfferLetterStaffSerializer(updated).data, status=status.HTTP_200_OK)


class OfferPDFDownloadView(APIView):
    """Staff download (or signed URL) for generated offer letter PDF."""

    permission_classes = [HasAnyDynamicRBACPermission]
    permission_options_map = {"GET": ("offers.read", "offers.create")}

    @extend_schema(
        tags=["Offers & Onboarding"],
        summary="Download or issue signed URL for Offer Letter PDF",
        parameters=[
            OpenApiParameter(name="issue_link", type=bool, required=False),
            OpenApiParameter(name="token", type=str, required=False),
        ],
        responses={200: {"type": "string", "format": "binary"}},
    )
    def get(self, request, offer_id):
        offer = get_object_or_404(_scoped_offers_queryset(request), id=offer_id)
        if not offer.pdf_file_path:
            return Response({"detail": "Offer PDF has not been generated yet (approve first)."}, 404)  # noqa: E501

        if request.query_params.get("issue_link") in {"1", "true", "yes"}:
            tok = issue_offer_pdf_download_token(offer=offer, user=request.user)
            return Response(
                {"download_url": f"/api/v1/offers/{offer.id}/pdf/?token={tok}", "expires_in_seconds": 300},  # noqa: E501
                status=status.HTTP_200_OK,
            )

        token = request.query_params.get("token")
        if token is not None and not verify_offer_pdf_download_token(
            token=token, offer=offer, user=request.user
        ):
            return Response({"detail": "Download token expired or invalid."}, status=403)

        try:
            pdf_bytes = read_offer_pdf_bytes(offer=offer)
        except (PermissionError, FileNotFoundError) as exc:
            return Response({"detail": str(exc)}, status=404)

        record_audit_event(
            company=offer.company,
            actor_user=request.user,
            action="offer.pdf_downloaded",
            module="offers",
            target_type="OfferLetter",
            target_id=str(offer.id),
            request=request,
        )
        resp = HttpResponse(pdf_bytes, content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="offer-{offer.id}.pdf"'
        return resp


class OfferExpirySweepView(APIView):
    """Run company-scoped day-5 reminders & expiry checks."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "offers.update"

    @extend_schema(
        tags=["Offers & Onboarding"],
        summary="Run day-5 validity reminders & auto-expiry sweep for own company",
        request=None,
        responses={200: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        res = process_offer_reminders_and_expiry_task(company_id=str(request.user.company_id))
        return Response(res, status=status.HTTP_200_OK)


class NextBestCandidatesView(APIView):
    """Suggest ranked backup candidates when an offer is declined or candidate did not join."""

    permission_classes = [HasAnyDynamicRBACPermission]
    permission_options_map = {"GET": ("offers.read", "offers.create", "onboarding.read")}

    @extend_schema(
        tags=["Offers & Onboarding"],
        summary="List suggested replacement candidates for a job",
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request, job_id):
        company = get_object_or_404(Company, id=request.user.company_id)
        job = get_object_or_404(Job, id=job_id, company=company)
        exclude_cid = request.query_params.get("exclude_candidate_id") or None
        suggestions = suggest_next_best_candidates(
            company=company, job=job, exclude_candidate_id=exclude_cid
        )
        return Response({"job_id": str(job.id), "suggestions": suggestions}, status=200)


class OnboardingQueueListView(APIView):
    """List onboarding records & 7-document checklists within company."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "onboarding.read"

    @extend_schema(
        tags=["Offers & Onboarding"],
        summary="List onboarding checklists and joining statuses",
        responses={200: OnboardingRecordSerializer(many=True)},
    )
    def get(self, request):
        records = _scoped_onboarding_queryset(request)
        return Response(OnboardingRecordSerializer(records, many=True).data, status=200)


class StaffOnboardingDocDownloadView(APIView):
    """Authorized staff download for candidate onboarding documents (audited)."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "onboarding.read"

    @extend_schema(
        tags=["Offers & Onboarding"],
        summary="Download or issue signed URL for private onboarding document",
        parameters=[
            OpenApiParameter(name="issue_link", type=bool, required=False),
            OpenApiParameter(name="token", type=str, required=False),
        ],
        responses={200: {"type": "string", "format": "binary"}},
    )
    def get(self, request, doc_id):
        doc = get_object_or_404(
            OnboardingDocument,
            id=doc_id,
            company_id=request.user.company_id,
        )
        if not doc.file_path:
            return Response({"detail": "No file uploaded for this checklist item."}, status=404)

        if request.query_params.get("issue_link") in {"1", "true", "yes"}:
            tok = issue_onboarding_doc_download_token(doc=doc, user=request.user)
            return Response(
                {
                    "download_url": f"/api/v1/onboarding/documents/{doc.id}/download/?token={tok}",
                    "expires_in_seconds": 300,
                },
                status=200,
            )

        token = request.query_params.get("token")
        if token is not None and not verify_onboarding_doc_download_token(
            token=token, doc=doc, user=request.user
        ):
            return Response({"detail": "Download token expired or invalid."}, status=403)

        try:
            raw_bytes = read_onboarding_doc_bytes(doc=doc)
        except (PermissionError, FileNotFoundError) as exc:
            return Response({"detail": str(exc)}, status=404)

        record_audit_event(
            company=doc.company,
            actor_user=request.user,
            action="onboarding.document_viewed",
            module="onboarding",
            target_type="OnboardingDocument",
            target_id=str(doc.id),
            request=request,
        )
        resp = HttpResponse(raw_bytes, content_type=doc.content_type or "application/octet-stream")
        resp["Content-Disposition"] = (
            f'attachment; filename="{doc.original_filename or doc.doc_type}"'
        )
        return resp


class StaffOnboardingDocReviewView(APIView):
    """HR verifies or rejects a candidate onboarding document (reason mandatory on reject)."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "onboarding.update"

    @extend_schema(
        tags=["Offers & Onboarding"],
        summary="Verify or reject an uploaded onboarding document",
        request=OnboardingDocReviewSerializer,
        responses={200: OnboardingDocumentSerializer},
    )
    def post(self, request, doc_id):
        doc = get_object_or_404(
            OnboardingDocument,
            id=doc_id,
            company_id=request.user.company_id,
        )
        serializer = OnboardingDocReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            updated = review_onboarding_document(
                doc=doc,
                reviewer=request.user,
                decision=serializer.validated_data["decision"],
                reason=serializer.validated_data.get("reason", ""),
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(OnboardingDocumentSerializer(updated).data, status=status.HTTP_200_OK)


class StaffSendJoiningReminderView(APIView):
    """Dispatch joining date reminder for company's accepted onboarding candidates."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "onboarding.update"

    @extend_schema(
        tags=["Offers & Onboarding"],
        summary="Dispatch joining reminders for accepted candidates",
        request=None,
        responses={200: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        res = send_joining_reminders_task(company_id=str(request.user.company_id))
        return Response(res, status=status.HTTP_200_OK)


class StaffConfirmJoiningView(APIView):
    """Confirm candidate Joined or Not Joined (requires HR Manager onboarding.approve)."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "onboarding.approve"

    @extend_schema(
        tags=["Offers & Onboarding"],
        summary="Confirm Joined or Not Joined (returns next-candidate suggestions if not joined)",
        request=ConfirmJoiningSerializer,
        responses={200: OpenApiTypes.OBJECT},
    )
    def post(self, request, onboarding_id):
        rec = get_object_or_404(
            OnboardingRecord,
            id=onboarding_id,
            company_id=request.user.company_id,
        )
        serializer = ConfirmJoiningSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            updated, suggestions = confirm_joining_outcome(
                onboarding=rec,
                actor=request.user,
                joining_status=serializer.validated_data["joining_status"],
                notes=serializer.validated_data.get("notes", ""),
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {
                "onboarding": OnboardingRecordSerializer(updated).data,
                "next_candidates": suggestions,
            },
            status=status.HTTP_200_OK,
        )


# -------------------------------------------------------------------------
# Client Portal Read-Only Offers & Joinings View (Agency Jobs)
# -------------------------------------------------------------------------


class ClientPortalOffersView(APIView):
    """Client Portal: see offers and joining statuses ONLY for own company agency jobs."""

    permission_classes = [IsClientPortalUser]

    @extend_schema(
        tags=["Client Portal"],
        summary="List offers and joining statuses for agency jobs",
        responses={200: OfferClientSummarySerializer(many=True)},
    )
    def get(self, request):
        offers = (
            OfferLetter.objects.filter(
                company_id=request.user.company_id,
                job__is_agency_job=True,
                status__in=[
                    OfferStatus.APPROVED,
                    OfferStatus.SENT,
                    OfferStatus.ACCEPTED,
                    OfferStatus.DECLINED,
                    OfferStatus.EXPIRED,
                ],
            )
            .select_related("candidate", "job", "onboarding_record")
            .order_by("-created_at")
        )
        return Response(OfferClientSummarySerializer(offers, many=True).data, status=200)


# -------------------------------------------------------------------------
# Candidate Portal Offer Acceptance (OTP) & 7-Doc Onboarding Views
# -------------------------------------------------------------------------


def _candidate_offers_queryset(request):
    from apps.candidates.models import Candidate

    return (
        OfferLetter.objects.filter(
            Candidate.owner_q(request.user),
            company_id=request.user.company_id,
            status__in=[
                OfferStatus.SENT,
                OfferStatus.ACCEPTED,
                OfferStatus.DECLINED,
                OfferStatus.EXPIRED,
            ],
        )
        .select_related("company", "job", "candidate")
        .order_by("-created_at")
    )


class CandidateOffersListView(APIView):
    """Candidate Portal: view own sent/responded offers."""

    permission_classes = [IsCandidatePortalUser]

    @extend_schema(
        tags=["Candidate Portal"],
        summary="List authenticated candidate's own offers",
        responses={200: OfferLetterCandidateSerializer(many=True)},
    )
    def get(self, request):
        offers = _candidate_offers_queryset(request)
        return Response(OfferLetterCandidateSerializer(offers, many=True).data, status=200)


class CandidateOfferPDFDownloadView(APIView):
    """Candidate Portal: download own offer letter PDF."""

    permission_classes = [IsCandidatePortalUser]

    @extend_schema(
        tags=["Candidate Portal"],
        summary="Download own Offer Letter PDF",
        responses={200: {"type": "string", "format": "binary"}},
    )
    def get(self, request, offer_id):
        offer = get_object_or_404(_candidate_offers_queryset(request), id=offer_id)
        if not offer.pdf_file_path:
            return Response({"detail": "Offer PDF unavailable."}, status=404)
        try:
            pdf_bytes = read_offer_pdf_bytes(offer=offer)
        except (PermissionError, FileNotFoundError) as exc:
            return Response({"detail": str(exc)}, status=404)
        resp = HttpResponse(pdf_bytes, content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="offer-{offer.id}.pdf"'
        return resp


class CandidateOfferOTPRequestView(APIView):
    """Candidate Portal: request hashed single-use email OTP to accept or decline an offer."""

    permission_classes = [IsCandidatePortalUser]
    throttle_scope = "otp_request"

    @extend_schema(
        tags=["Candidate Portal"],
        summary="Request single-use email OTP for offer acceptance or decline",
        request=OfferOTPRequestSerializer,
        responses={200: OpenApiTypes.OBJECT},
    )
    def post(self, request, offer_id):
        offer = get_object_or_404(_candidate_offers_queryset(request), id=offer_id)
        serializer = OfferOTPRequestSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        try:
            challenge = request_offer_acceptance_otp(
                offer=offer,
                candidate_user=request.user,
                action_intended=serializer.validated_data["action_intended"],
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {
                "detail": "Verification code dispatched to your registered email.",
                "expires_at": challenge.expires_at.isoformat(),
            },
            status=status.HTTP_200_OK,
        )


class CandidateOfferRespondView(APIView):
    """Candidate Portal: accept or decline offer using email OTP (records time & IP)."""

    permission_classes = [IsCandidatePortalUser]
    throttle_scope = "otp_verify"

    @extend_schema(
        tags=["Candidate Portal"],
        summary="Accept or decline sent offer via email OTP",
        request=OfferRespondSerializer,
        responses={200: OpenApiTypes.OBJECT},
    )
    def post(self, request, offer_id):
        offer = get_object_or_404(_candidate_offers_queryset(request), id=offer_id)
        serializer = OfferRespondSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            updated, suggestions = respond_to_offer_with_otp(
                offer=offer,
                candidate_user=request.user,
                action=serializer.validated_data["action"],
                otp_code=serializer.validated_data["otp"],
                decline_reason=serializer.validated_data.get("decline_reason", ""),
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {
                "offer": OfferLetterCandidateSerializer(updated).data,
                "next_candidates_count": len(suggestions),
            },
            status=status.HTTP_200_OK,
        )


class CandidateOnboardingChecklistView(APIView):
    """Candidate Portal: view own onboarding joining status and 7 document checklist items."""

    permission_classes = [IsCandidatePortalUser]

    @extend_schema(
        tags=["Candidate Portal"],
        summary="Get own onboarding joining status and 7-document checklist",
        responses={200: OnboardingRecordSerializer(many=True)},
    )
    def get(self, request):
        from apps.candidates.models import Candidate

        records = (
            OnboardingRecord.objects.filter(
                Candidate.owner_q(request.user),
                company_id=request.user.company_id,
            )
            .select_related("application", "application__job", "candidate", "offer", "confirmed_by")
            .order_by("-created_at")
        )
        return Response(OnboardingRecordSerializer(records, many=True).data, status=200)


class CandidateOnboardingDocUploadView(APIView):
    """Candidate Portal: upload or re-upload an onboarding verification document."""

    permission_classes = [IsCandidatePortalUser]
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        tags=["Candidate Portal"],
        summary="Upload or re-upload an onboarding document slot",
        request=OnboardingDocUploadSerializer,
        responses={200: OnboardingDocumentSerializer},
    )
    def post(self, request, doc_id):
        from apps.candidates.models import Candidate

        doc = get_object_or_404(
            OnboardingDocument.objects.filter(Candidate.owner_q(request.user)),
            id=doc_id,
            company_id=request.user.company_id,
        )
        serializer = OnboardingDocUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            updated = upload_onboarding_document_file(
                doc=doc,
                candidate_user=request.user,
                uploaded_file=serializer.validated_data["file"],
                sensitive_reference=serializer.validated_data.get("sensitive_reference", ""),
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(OnboardingDocumentSerializer(updated).data, status=status.HTTP_200_OK)
