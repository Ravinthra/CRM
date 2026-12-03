"""REST API views for M7 Client Portal, Candidate Sharing, Hire Confidence & HR Decisions."""

from __future__ import annotations

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import PortalType, User
from apps.assessments.models import AssessmentAttempt
from apps.candidates.models import ScreeningResult
from apps.hiring.models import (
    ClientJobRequest,
    ClientOrganization,
    ClientUser,
    HireConfidenceReport,
    HRInterview,
    SharedCandidateRecord,
)
from apps.hiring.serializers import (
    ClientCandidateDecisionSerializer,
    ClientFeedbackSerializer,
    ClientJobRequestCreateSerializer,
    ClientJobRequestSerializer,
    ClientOrganizationCreateSerializer,
    ClientOrganizationSerializer,
    ConvertClientJobRequestSerializer,
    HireConfidenceReportSerializer,
    HRApplicationQueueItemSerializer,
    HRFeedbackSerializer,
    HRFinalDecisionInputSerializer,
    HRInterviewScheduleSerializer,
    HRInterviewSerializer,
    ShareCandidateCreateSerializer,
    SharedCandidateSummarySerializer,
    SharedCandidateUpdateSerializer,
)
from apps.hiring.services import (
    build_application_full_history,
    convert_client_job_request_to_job,
    create_client_job_request,
    ensure_default_client_org_for_company,
    generate_application_hire_confidence_report,
    get_client_permitted_recording_payload,
    record_hr_decision,
    schedule_hr_interview,
    share_candidate_with_client,
    submit_client_candidate_decision,
    update_shared_candidate_access,
)
from apps.interviews.models import Interview
from apps.jobs.models import Application
from apps.jobs.serializers import JobSerializer
from apps.rbac.permissions import HasDynamicRBACPermission, IsClientPortalUser
from apps.tenants.models import Company
from apps.tenants.services import record_audit_event


def _client_shares_queryset_for_user(user):
    """Return ONLY SharedCandidateRecord rows belonging to this Client's org & company."""
    qs = (
        SharedCandidateRecord.objects.filter(company_id=user.company_id)
        .select_related("client", "candidate", "job", "application", "shared_by")
        .prefetch_related("feedback_entries__author")
        .order_by("-created_at")
    )
    membership = ClientUser.objects.filter(company_id=user.company_id, user=user).first()
    if membership is not None:
        return qs.filter(Q(client_id=membership.client_id) | Q(shared_with_user=user))
    return qs.filter(Q(shared_with_user=user) | Q(client__contact_email__iexact=user.email))


def _scoped_applications_queryset(request):
    qs = (
        Application.objects.filter(company_id=request.user.company_id)
        .select_related("candidate", "job", "job__created_by")
        .order_by("-updated_at")
    )
    scope = getattr(request, "rbac_scope", "own")
    if scope == "assigned":
        hr_ids = HRInterview.objects.filter(
            company_id=request.user.company_id,
            hr_reviewer=request.user,
        ).values_list("application_id", flat=True)
        r1_ids = Interview.objects.filter(
            company_id=request.user.company_id,
            interviewer=request.user,
        ).values_list("application_id", flat=True)
        r2_ids = AssessmentAttempt.objects.filter(
            company_id=request.user.company_id,
            assigned_reviewer=request.user,
        ).values_list("application_id", flat=True)
        qs = qs.filter(Q(id__in=hr_ids) | Q(id__in=r1_ids) | Q(id__in=r2_ids))
    elif scope == "own":
        hr_ids = HRInterview.objects.filter(
            company_id=request.user.company_id,
            scheduled_by=request.user,
        ).values_list("application_id", flat=True)
        rev_ids = HRInterview.objects.filter(
            company_id=request.user.company_id,
            hr_reviewer=request.user,
        ).values_list("application_id", flat=True)
        share_ids = SharedCandidateRecord.objects.filter(
            company_id=request.user.company_id,
            shared_by=request.user,
        ).values_list("application_id", flat=True)
        qs = qs.filter(
            Q(job__created_by=request.user)
            | Q(id__in=hr_ids)
            | Q(id__in=rev_ids)
            | Q(id__in=share_ids)
        ).distinct()
    elif scope == "team" and request.user.department:
        qs = qs.filter(job__created_by__department=request.user.department)
    return qs


class ClientPortalJobRequestsView(APIView):
    """Client Portal: list own company client job requests & submit a new requisition."""

    permission_classes = [IsClientPortalUser]

    @extend_schema(
        tags=["Client Portal"],
        summary="List client job requests in Client Portal",
        responses={200: ClientJobRequestSerializer(many=True)},
    )
    def get(self, request):
        company = get_object_or_404(Company, id=request.user.company_id)
        membership = ClientUser.objects.filter(company=company, user=request.user).first()
        qs = ClientJobRequest.objects.filter(company=company).select_related(
            "client", "requested_by", "converted_job"
        )
        if membership:
            qs = qs.filter(Q(client=membership.client) | Q(requested_by=request.user))
        else:
            qs = qs.filter(requested_by=request.user)
        return Response(ClientJobRequestSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Client Portal"],
        summary="Submit a new job requisition request from Client Portal",
        request=ClientJobRequestCreateSerializer,
        responses={201: ClientJobRequestSerializer},
    )
    def post(self, request):
        company = get_object_or_404(Company, id=request.user.company_id)
        serializer = ClientJobRequestCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            job_req = create_client_job_request(
                company=company,
                requested_by=request.user,
                title=data["title"],
                department=data.get("department", "Engineering"),
                description=data["description"],
                skills=data.get("skills_json", []),
                min_experience_years=data["min_experience_years"],
                max_experience_years=data["max_experience_years"],
                salary_min_inr=data["salary_min_inr"],
                salary_max_inr=data["salary_max_inr"],
                location=data.get("location", "Bengaluru, India"),
                openings_count=data["openings_count"],
                client_id=data.get("client_id"),
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(ClientJobRequestSerializer(job_req).data, status=status.HTTP_201_CREATED)


class ClientPortalSharedCandidatesView(APIView):
    """Client Portal: view ONLY candidates explicitly shared with the authenticated Client."""

    permission_classes = [IsClientPortalUser]

    @extend_schema(
        tags=["Client Portal"],
        summary="List candidates explicitly shared with this Client",
        responses={200: SharedCandidateSummarySerializer(many=True)},
    )
    def get(self, request):
        shares = _client_shares_queryset_for_user(request.user)
        return Response(
            SharedCandidateSummarySerializer(shares, many=True).data,
            status=status.HTTP_200_OK,
        )


class ClientPortalSharedCandidateDetailView(APIView):
    """Client Portal: view detailed scores & feedback ONLY for an explicitly shared candidate."""

    permission_classes = [IsClientPortalUser]

    @extend_schema(
        tags=["Client Portal"],
        summary="Inspect an explicitly shared candidate (404 if unshared/cross-company)",
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request, share_id):
        share = get_object_or_404(_client_shares_queryset_for_user(request.user), id=share_id)
        company = get_object_or_404(Company, id=request.user.company_id)
        history = build_application_full_history(
            company=company,
            application=share.application,
            include_recordings=share.allow_recording_access,
        )
        record_audit_event(
            company=company,
            actor_user=request.user,
            action="client.shared_candidate_viewed",
            module="hiring",
            target_type="SharedCandidateRecord",
            target_id=str(share.id),
            request=request,
        )
        return Response(
            {
                "share": SharedCandidateSummarySerializer(share).data,
                "history": history,
            },
            status=status.HTTP_200_OK,
        )


class ClientPortalSharedRecordingView(APIView):
    """Client Portal: strictly gated recording/transcript access per Q-003 (default denied)."""

    permission_classes = [IsClientPortalUser]

    @extend_schema(
        tags=["Client Portal"],
        summary="Access permitted interview recording/transcript (403 unless allow_recording_access)",  # noqa: E501
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request, share_id):
        share = get_object_or_404(_client_shares_queryset_for_user(request.user), id=share_id)
        allowed, payload = get_client_permitted_recording_payload(
            share=share,
            client_user=request.user,
            request=request,
        )
        if not allowed:
            return Response(payload, status=status.HTTP_403_FORBIDDEN)
        return Response(payload, status=status.HTTP_200_OK)


class ClientPortalSharedCandidateDecisionView(APIView):
    """Client Portal: comment, shortlist, approve for interview, or reject a shared candidate."""

    permission_classes = [IsClientPortalUser]

    @extend_schema(
        tags=["Client Portal"],
        summary="Submit Client review comment, shortlist, approval, or rejection",
        request=ClientCandidateDecisionSerializer,
        responses={200: OpenApiTypes.OBJECT},
    )
    def post(self, request, share_id):
        share = get_object_or_404(_client_shares_queryset_for_user(request.user), id=share_id)
        serializer = ClientCandidateDecisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            updated_share, fb = submit_client_candidate_decision(
                share=share,
                client_user=request.user,
                action=serializer.validated_data["action"],
                comment=serializer.validated_data.get("comment", ""),
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {
                "share": SharedCandidateSummarySerializer(updated_share).data,
                "feedback": ClientFeedbackSerializer(fb).data,
            },
            status=status.HTTP_200_OK,
        )


class ClientOrganizationListCreateView(APIView):
    """Staff Hiring: list or create Client organizations within own company."""

    permission_classes = [HasDynamicRBACPermission]
    permission_map = {
        "GET": "candidates.read",
        "POST": "jobs.create",
    }

    @extend_schema(
        tags=["Hiring & Client Review"],
        summary="List Client organizations for active company",
        responses={200: ClientOrganizationSerializer(many=True)},
    )
    def get(self, request):
        company = get_object_or_404(Company, id=request.user.company_id)
        ensure_default_client_org_for_company(company)
        clients = ClientOrganization.objects.filter(company=company).order_by("name")
        return Response(
            ClientOrganizationSerializer(clients, many=True).data,
            status=status.HTTP_200_OK,
        )

    @extend_schema(
        tags=["Hiring & Client Review"],
        summary="Create a Client organization in active company",
        request=ClientOrganizationCreateSerializer,
        responses={201: ClientOrganizationSerializer},
    )
    def post(self, request):
        company = get_object_or_404(Company, id=request.user.company_id)
        serializer = ClientOrganizationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        client = ClientOrganization.objects.create(
            company=company,
            name=data["name"].strip(),
            contact_email=data.get("contact_email", "").strip(),
            industry=data.get("industry", "").strip(),
            allow_recording_access=bool(data.get("allow_recording_access", False)),
        )
        return Response(ClientOrganizationSerializer(client).data, status=status.HTTP_201_CREATED)


class RecruiterClientUserProvisionView(APIView):
    """Recruiter/Staff: create a Client Portal user and return a 24h direct setup code/QR."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "jobs.create"

    @extend_schema(
        tags=["Hiring & Client Review"],
        summary="Create Client Portal login account and generate 24-hour direct setup code + QR",
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "email": {"type": "string", "format": "email"},
                    "full_name": {"type": "string"},
                    "title": {"type": "string"},
                },
                "required": ["email", "full_name"],
            }
        },
        responses={201: OpenApiTypes.OBJECT},
    )
    @transaction.atomic
    def post(self, request, client_id):
        from apps.accounts.services import issue_setup_code
        from apps.rbac.models import Role, UserRole

        company = get_object_or_404(Company, id=request.user.company_id)
        client_org = get_object_or_404(ClientOrganization, id=client_id, company=company)
        email = str(request.data.get("email") or "").strip().lower()
        full_name = str(request.data.get("full_name") or "").strip()
        title = str(request.data.get("title") or "Hiring Stakeholder").strip()[:120]
        if not email or "@" not in email or not full_name:
            return Response(
                {"detail": "Valid email and full_name are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = User.objects.filter(
            company=company, email=email, portal_type=PortalType.CLIENT
        ).first()
        if user is None:
            user = User.objects.create_user(
                email=email,
                full_name=full_name,
                password=None,
                company=company,
                portal_type=PortalType.CLIENT,
            )
            client_role = Role.objects.filter(company=company, name="Client").first()
            if client_role is not None:
                UserRole.objects.get_or_create(company=company, user=user, role=client_role)

        ClientUser.objects.get_or_create(
            company=company,
            client=client_org,
            user=user,
            defaults={"title": title},
        )
        setup_handoff = issue_setup_code(user=user, issued_by=request.user, request=request)
        return Response(
            {
                "user_id": str(user.id),
                "client_id": str(client_org.id),
                "email": user.email,
                "full_name": user.full_name,
                "setup_handoff": setup_handoff,
            },
            status=status.HTTP_201_CREATED,
        )


class StaffClientJobRequestsView(APIView):
    """Staff Hiring: list Client job requests scoped to company/role."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "jobs.read"

    @extend_schema(
        tags=["Hiring & Client Review"],
        summary="List Client job requisition requests",
        responses={200: ClientJobRequestSerializer(many=True)},
    )
    def get(self, request):
        qs = ClientJobRequest.objects.filter(
            company_id=request.user.company_id
        ).select_related("client", "requested_by", "converted_job")
        scope = getattr(request, "rbac_scope", "own")
        if scope == "assigned":
            qs = qs.filter(converted_by=request.user)
        elif scope == "own":
            qs = qs.filter(
                Q(status=ClientJobRequest.RequestStatus.SUBMITTED)
                | Q(converted_by=request.user)
                | Q(converted_job__created_by=request.user)
            )
        return Response(ClientJobRequestSerializer(qs, many=True).data, status=status.HTTP_200_OK)


class StaffConvertClientJobRequestView(APIView):
    """Staff Hiring: convert a ClientJobRequest into a Pending Approval agency Job."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "jobs.create"

    @extend_schema(
        tags=["Hiring & Client Review"],
        summary="Convert ClientJobRequest into an agency Job requisition",
        request=ConvertClientJobRequestSerializer,
        responses={200: OpenApiTypes.OBJECT},
    )
    def post(self, request, request_id):
        job_req = get_object_or_404(
            ClientJobRequest,
            id=request_id,
            company_id=request.user.company_id,
        )
        serializer = ConvertClientJobRequestSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        try:
            updated_req, job = convert_client_job_request_to_job(
                job_request=job_req,
                actor=request.user,
                blind_screening_enabled=serializer.validated_data.get(
                    "blind_screening_enabled", False
                ),
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {
                "job_request": ClientJobRequestSerializer(updated_req).data,
                "job": JobSerializer(job).data,
            },
            status=status.HTTP_200_OK,
        )


class StaffSharedCandidatesView(APIView):
    """Staff Hiring: list shared candidate records or explicitly share a candidate to a client."""

    permission_classes = [HasDynamicRBACPermission]
    permission_map = {
        "GET": "candidates.read",
        "POST": "interviews.create",
    }

    @extend_schema(
        tags=["Hiring & Client Review"],
        summary="List explicitly shared candidate records",
        responses={200: SharedCandidateSummarySerializer(many=True)},
    )
    def get(self, request):
        qs = (
            SharedCandidateRecord.objects.filter(company_id=request.user.company_id)
            .select_related("client", "candidate", "job", "application", "shared_by")
            .prefetch_related("feedback_entries__author")
            .order_by("-created_at")
        )
        scope = getattr(request, "rbac_scope", "all")
        if scope == "assigned":
            qs = qs.none()
        elif scope == "own":
            qs = qs.filter(Q(shared_by=request.user) | Q(job__created_by=request.user))
        return Response(
            SharedCandidateSummarySerializer(qs, many=True).data,
            status=status.HTTP_200_OK,
        )

    @extend_schema(
        tags=["Hiring & Client Review"],
        summary="Share an application/candidate explicitly with a Client organization",
        request=ShareCandidateCreateSerializer,
        responses={201: SharedCandidateSummarySerializer},
    )
    def post(self, request):
        company = get_object_or_404(Company, id=request.user.company_id)
        serializer = ShareCandidateCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        app = get_object_or_404(
            _scoped_applications_queryset(request),
            id=data["application_id"],
        )
        try:
            share = share_candidate_with_client(
                company=company,
                application=app,
                shared_by=request.user,
                client_id=data.get("client_id"),
                shared_with_user_id=data.get("shared_with_user_id"),
                share_note=data.get("share_note", ""),
                allow_recording_access=data.get("allow_recording_access", False),
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            SharedCandidateSummarySerializer(share).data,
            status=status.HTTP_201_CREATED,
        )


class StaffSharedCandidateUpdateView(APIView):
    """Staff Hiring: toggle allow_recording_access or share note on a shared candidate."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "interviews.update"

    @extend_schema(
        tags=["Hiring & Client Review"],
        summary="Update recording permission or share note for a shared candidate",
        request=SharedCandidateUpdateSerializer,
        responses={200: SharedCandidateSummarySerializer},
    )
    def patch(self, request, share_id):
        share = get_object_or_404(
            SharedCandidateRecord,
            id=share_id,
            company_id=request.user.company_id,
        )
        serializer = SharedCandidateUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = update_shared_candidate_access(
            share=share,
            actor=request.user,
            allow_recording_access=serializer.validated_data.get("allow_recording_access"),
            share_note=serializer.validated_data.get("share_note"),
            request=request,
        )
        return Response(SharedCandidateSummarySerializer(updated).data, status=status.HTTP_200_OK)


class HRApplicationsSummaryView(APIView):
    """Staff Hiring: queue of applications with multi-round scores, shares, and HR decision."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "interviews.read"

    @extend_schema(
        tags=["Hiring & Client Review"],
        summary="List company applications for Client Sharing and HR Decision",
        responses={200: HRApplicationQueueItemSerializer(many=True)},
    )
    def get(self, request):
        apps = list(_scoped_applications_queryset(request)[:80])
        app_ids = [a.id for a in apps]
        company_id = request.user.company_id

        screenings = {
            sr.application_id: float(sr.match_score)
            for sr in ScreeningResult.objects.filter(
                company_id=company_id, application_id__in=app_ids
            )
        }
        round1s: dict = {}
        for iv in (
            Interview.objects.filter(company_id=company_id, application_id__in=app_ids)
            .select_related("scorecard")
            .order_by("created_at")
        ):
            sc = getattr(iv, "scorecard", None)
            if sc is not None:
                round1s[iv.application_id] = float(sc.weighted_total_score)
        round2s: dict = {}
        for att in AssessmentAttempt.objects.filter(
            company_id=company_id, application_id__in=app_ids
        ).order_by("created_at"):
            round2s[att.application_id] = float(att.total_score)

        shares: dict = {}
        for sh in SharedCandidateRecord.objects.filter(
            company_id=company_id, application_id__in=app_ids
        ).order_by("created_at"):
            shares[sh.application_id] = sh.status

        reports: dict = {}
        for hcr in HireConfidenceReport.objects.filter(
            company_id=company_id, application_id__in=app_ids
        ).order_by("created_at"):
            reports[hcr.application_id] = (float(hcr.confidence_score), hcr.recommendation)

        hr_decisions: dict = {}
        for hr_iv in HRInterview.objects.filter(
            company_id=company_id, application_id__in=app_ids
        ).order_by("created_at"):
            hr_decisions[hr_iv.application_id] = hr_iv.final_decision

        payload = []
        for app in apps:
            conf_tuple = reports.get(app.id)
            payload.append(
                {
                    "application_id": app.id,
                    "candidate_id": app.candidate_id,
                    "candidate_name": app.candidate.full_name,
                    "candidate_role": app.candidate.current_role or "",
                    "job_id": app.job_id,
                    "job_title": app.job.title,
                    "is_agency_job": app.job.is_agency_job,
                    "status": app.status,
                    "screening_score": screenings.get(app.id),
                    "round1_score": round1s.get(app.id),
                    "round2_score": round2s.get(app.id),
                    "client_share_status": shares.get(app.id),
                    "confidence_score": conf_tuple[0] if conf_tuple else None,
                    "recommendation": conf_tuple[1] if conf_tuple else None,
                    "latest_hr_decision": hr_decisions.get(app.id),
                    "updated_at": app.updated_at,
                }
            )
        return Response(
            HRApplicationQueueItemSerializer(payload, many=True).data,
            status=status.HTTP_200_OK,
        )


class ApplicationFullHistoryView(APIView):
    """Staff Hiring: full multi-round history + Hire Confidence + HR interviews/feedback."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "interviews.read"

    @extend_schema(
        tags=["Hiring & Client Review"],
        summary="Retrieve full application history across all hiring stages",
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request, application_id):
        app = get_object_or_404(_scoped_applications_queryset(request), id=application_id)
        company = get_object_or_404(Company, id=request.user.company_id)
        data = build_application_full_history(
            company=company,
            application=app,
            include_recordings=True,
        )
        return Response(data, status=status.HTTP_200_OK)


class GenerateHireConfidenceReportView(APIView):
    """Staff Hiring: synthesize cross-round AI Hire Confidence Report via Shared AI Gateway."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "interviews.create"

    @extend_schema(
        tags=["Hiring & Client Review"],
        summary="Generate one-page AI Hire Confidence Report for an application",
        request=None,
        responses={201: HireConfidenceReportSerializer},
    )
    def post(self, request, application_id):
        app = get_object_or_404(_scoped_applications_queryset(request), id=application_id)
        company = get_object_or_404(Company, id=request.user.company_id)
        report = generate_application_hire_confidence_report(
            company=company,
            application=app,
            generated_by=request.user,
            request=request,
        )
        return Response(
            HireConfidenceReportSerializer(report).data,
            status=status.HTTP_201_CREATED,
        )


class HRInterviewListCreateView(APIView):
    """Staff Hiring: list HR interviews (respecting scope) or schedule with Teams/Meet link."""

    permission_classes = [HasDynamicRBACPermission]
    permission_map = {
        "GET": "interviews.read",
        "POST": "interviews.create",
    }

    @extend_schema(
        tags=["Hiring & Client Review"],
        summary="List scheduled HR final interviews",
        responses={200: HRInterviewSerializer(many=True)},
    )
    def get(self, request):
        qs = HRInterview.objects.filter(company_id=request.user.company_id).select_related(
            "candidate", "job", "application", "hr_reviewer", "scheduled_by", "decided_by"
        )
        scope = getattr(request, "rbac_scope", "own")
        if scope == "assigned":
            qs = qs.filter(hr_reviewer=request.user)
        elif scope == "own":
            qs = qs.filter(
                Q(scheduled_by=request.user)
                | Q(hr_reviewer=request.user)
                | Q(job__created_by=request.user)
            )
        return Response(HRInterviewSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Hiring & Client Review"],
        summary="Schedule HR Interview with Microsoft Teams / Google Meet link",
        request=HRInterviewScheduleSerializer,
        responses={201: HRInterviewSerializer},
    )
    def post(self, request):
        company = get_object_or_404(Company, id=request.user.company_id)
        serializer = HRInterviewScheduleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        app = get_object_or_404(_scoped_applications_queryset(request), id=data["application_id"])
        try:
            hr_iv = schedule_hr_interview(
                company=company,
                application=app,
                scheduled_by=request.user,
                scheduled_start_at=data["scheduled_start_at"],
                duration_minutes=data["duration_minutes"],
                meeting_provider=data["meeting_provider"],
                hr_reviewer_id=data.get("hr_reviewer_id"),
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(HRInterviewSerializer(hr_iv).data, status=status.HTTP_201_CREATED)


class HRFinalDecisionView(APIView):
    """Save final HR selection decision (strictly requires interviews.approve & reason+feedback)."""  # noqa: E501

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "interviews.approve"

    @extend_schema(
        tags=["Hiring & Client Review"],
        summary="Finalize HR decision (Selected / Rejected / On hold) with mandatory feedback+reason",  # noqa: E501
        request=HRFinalDecisionInputSerializer,
        responses={200: OpenApiTypes.OBJECT},
    )
    def post(self, request, application_id):
        company = get_object_or_404(Company, id=request.user.company_id)
        app = get_object_or_404(
            Application,
            id=application_id,
            company=company,
        )
        serializer = HRFinalDecisionInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            fb, hr_iv, updated_app = record_hr_decision(
                company=company,
                application=app,
                decided_by=request.user,
                decision=data["decision"],
                feedback_notes=data.get("feedback_notes", ""),
                decision_reason=data.get("decision_reason", ""),
                communication_rating=data.get("communication_rating", 4),
                culture_fit_rating=data.get("culture_fit_rating", 4),
                compensation_alignment=data.get("compensation_alignment", ""),
                hr_interview_id=data.get("hr_interview_id"),
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {
                "application_status": updated_app.status,
                "feedback": HRFeedbackSerializer(fb).data,
                "hr_interview": HRInterviewSerializer(hr_iv).data if hr_iv else None,
            },
            status=status.HTTP_200_OK,
        )
