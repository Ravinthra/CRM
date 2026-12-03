"""Views for M2 Jobs, Approval, Publishing, Career Pages, Feeds, Applications & CV Downloads."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.storage import (
    issue_cv_download_token,
    read_cv_bytes,
    verify_cv_download_token,
)
from apps.jobs.models import Application, Job, JobSource, JobStatus
from apps.jobs.serializers import (
    ApplicationSerializer,
    ApplicationStatusUpdateSerializer,
    EmailIngestionRecordSerializer,
    EmailIngestionRequestSerializer,
    JobApproveSerializer,
    JobCreateUpdateSerializer,
    JobSerializer,
    JobSourceSerializer,
    JobTransitionSerializer,
    PublicApplicationCreateSerializer,
    PublicJobSerializer,
    StaffReferralCreateSerializer,
)
from apps.jobs.services import (
    DuplicateJobApplicationError,
    create_job_with_rounds,
    ensure_default_sources,
    ingest_application_email,
    submit_application,
    transition_application_status,
    transition_job_status,
)
from apps.rbac.permissions import (
    HasDynamicRBACPermission,
    IsCandidatePortalUser,
    IsClientPortalUser,
)
from apps.tenants.models import Company
from apps.tenants.services import record_audit_event


def _scoped_jobs_queryset(request):
    qs = (
        Job.objects.filter(company_id=request.user.company_id)
        .select_related("created_by", "approved_by")
        .prefetch_related("rounds", "status_history__changed_by")
        .annotate(applications_count=Count("applications"))
        .order_by("-created_at")
    )
    scope = getattr(request, "rbac_scope", "own")
    if scope == "own":
        qs = qs.filter(created_by=request.user)
    elif scope == "team" and request.user.department:
        qs = qs.filter(created_by__department=request.user.department)
    return qs


def _scoped_applications_queryset(request):
    qs = (
        Application.objects.filter(company_id=request.user.company_id)
        .select_related("job", "candidate", "source", "screening_result")
        .prefetch_related("status_history__changed_by")
    )
    scope = getattr(request, "rbac_scope", "own")
    if scope == "own":
        qs = qs.filter(job__created_by=request.user)
    elif scope == "team" and request.user.department:
        qs = qs.filter(job__created_by__department=request.user.department)
    return qs


class JobListCreateView(APIView):
    """List or create company job requisitions (RBAC + tenant scoped)."""

    permission_classes = [HasDynamicRBACPermission]
    permission_map = {
        "GET": "jobs.read",
        "POST": "jobs.create",
    }

    @extend_schema(
        tags=["Jobs"],
        summary="List company jobs (scoped by all/team/own/assigned)",
        parameters=[OpenApiParameter(name="status", type=str, required=False)],
        responses={200: JobSerializer(many=True)},
    )
    def get(self, request):
        qs = _scoped_jobs_queryset(request)
        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)
        return Response(JobSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Jobs"],
        summary="Create a new Draft job requisition with interview rounds",
        request=JobCreateUpdateSerializer,
        responses={201: JobSerializer},
    )
    def post(self, request):
        serializer = JobCreateUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        rounds_data = data.pop("rounds", None)
        job = create_job_with_rounds(
            company=request.user.company,
            created_by=request.user,
            validated_data=data,
            rounds_data=rounds_data,
            request=request,
        )
        return Response(JobSerializer(job).data, status=status.HTTP_201_CREATED)


class JobDetailView(APIView):
    """Retrieve, update, or delete a job strictly inside current company & scope."""

    permission_classes = [HasDynamicRBACPermission]
    permission_map = {
        "GET": "jobs.read",
        "PATCH": "jobs.update",
        "DELETE": "jobs.delete",
    }

    @extend_schema(tags=["Jobs"], summary="Get job detail", responses={200: JobSerializer})
    def get(self, request, job_id):
        job = get_object_or_404(_scoped_jobs_queryset(request), id=job_id)
        return Response(JobSerializer(job).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Jobs"],
        summary="Update job details",
        request=JobCreateUpdateSerializer,
        responses={200: JobSerializer},
    )
    def patch(self, request, job_id):
        job = get_object_or_404(_scoped_jobs_queryset(request), id=job_id)
        serializer = JobCreateUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        data.pop("rounds", None)
        for key, val in data.items():
            setattr(job, key, val)
        try:
            job.full_clean()
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        job.save()
        record_audit_event(
            company=job.company,
            actor_user=request.user,
            action="job.updated",
            module="jobs",
            target_type="Job",
            target_id=str(job.id),
            request=request,
        )
        return Response(JobSerializer(job).data, status=status.HTTP_200_OK)

    @extend_schema(tags=["Jobs"], summary="Cancel/close draft job", responses={204: None})
    def delete(self, request, job_id):
        job = get_object_or_404(_scoped_jobs_queryset(request), id=job_id)
        if job.status != JobStatus.DRAFT:
            return Response(
                {"detail": "Only Draft jobs can be deleted; close active jobs via status API."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        job_id_str = str(job.id)
        job.delete()
        record_audit_event(
            company=request.user.company,
            actor_user=request.user,
            action="job.deleted",
            module="jobs",
            target_type="Job",
            target_id=job_id_str,
            request=request,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class JobSubmitApprovalView(APIView):
    """Submit a Draft job for HR Manager / Client approval."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "jobs.update"

    @extend_schema(
        tags=["Jobs"],
        summary="Submit Draft job for approval",
        request=JobApproveSerializer,
        responses={200: JobSerializer},
    )
    def post(self, request, job_id):
        job = get_object_or_404(_scoped_jobs_queryset(request), id=job_id)
        serializer = JobApproveSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        try:
            updated = transition_job_status(
                job=job,
                to_status=JobStatus.PENDING_APPROVAL,
                actor=request.user,
                reason=serializer.validated_data.get("reason", "Submitted for approval"),
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(JobSerializer(updated).data, status=status.HTTP_200_OK)


class JobApprovePublishView(APIView):
    """Approve & publish a Pending Approval job (requires jobs.approve)."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "jobs.approve"

    @extend_schema(
        tags=["Jobs"],
        summary="Approve and publish job (HR Manager / authorized approver)",
        request=JobApproveSerializer,
        responses={200: JobSerializer},
    )
    def post(self, request, job_id):
        job = get_object_or_404(_scoped_jobs_queryset(request), id=job_id)
        serializer = JobApproveSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        try:
            updated = transition_job_status(
                job=job,
                to_status=JobStatus.OPEN,
                actor=request.user,
                reason=serializer.validated_data.get("reason", "Approved for publishing"),
                approve_and_publish=True,
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(JobSerializer(updated).data, status=status.HTTP_200_OK)


class JobStatusUpdateView(APIView):
    """Hold, reopen, or close an existing job requisition."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "jobs.update"

    @extend_schema(
        tags=["Jobs"],
        summary="Change job status (open, on_hold, closed_filled, closed_cancelled)",
        request=JobTransitionSerializer,
        responses={200: JobSerializer},
    )
    def post(self, request, job_id):
        job = get_object_or_404(_scoped_jobs_queryset(request), id=job_id)
        serializer = JobTransitionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        target_status = serializer.validated_data["status"]
        if target_status == JobStatus.OPEN and job.status == JobStatus.PENDING_APPROVAL:
            return Response(
                {"detail": "Use the /approve/ endpoint to publish pending approval jobs."},
                status=status.HTTP_403_FORBIDDEN,
            )
        try:
            updated = transition_job_status(
                job=job,
                to_status=target_status,
                actor=request.user,
                reason=serializer.validated_data.get("reason", ""),
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(JobSerializer(updated).data, status=status.HTTP_200_OK)


class JobSourceListCreateView(APIView):
    """List or configure job sources and source cost ledger for current company."""

    permission_classes = [HasDynamicRBACPermission]
    permission_map = {
        "GET": "jobs.read",
        "POST": "jobs.create",
    }

    @extend_schema(
        tags=["Jobs"],
        summary="List company application sources",
        responses={200: JobSourceSerializer(many=True)},
    )
    def get(self, request):
        ensure_default_sources(request.user.company)
        qs = JobSource.objects.filter(company_id=request.user.company_id).order_by("name")
        return Response(JobSourceSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Jobs"],
        summary="Create custom recruitment source",
        request=JobSourceSerializer,
        responses={201: JobSourceSerializer},
    )
    def post(self, request):
        serializer = JobSourceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        src = serializer.save(company=request.user.company)
        return Response(JobSourceSerializer(src).data, status=status.HTTP_201_CREATED)


class JobApplicationsListView(APIView):
    """List applications for a specific job within current company & scope."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "candidates.read"

    @extend_schema(
        tags=["Applications"],
        summary="List applications for a job",
        responses={200: ApplicationSerializer(many=True)},
    )
    def get(self, request, job_id):
        job = get_object_or_404(_scoped_jobs_queryset(request), id=job_id)
        apps = (
            Application.objects.filter(company_id=request.user.company_id, job=job)
            .select_related("job", "candidate", "source", "screening_result")
            .prefetch_related("status_history__changed_by")
            .order_by("-created_at")
        )
        return Response(ApplicationSerializer(apps, many=True).data, status=status.HTTP_200_OK)


class CompanyApplicationsListView(APIView):
    """List all applications across company jobs visible to the actor."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "candidates.read"

    @extend_schema(
        tags=["Applications"],
        summary="List company applications (RBAC-scoped)",
        parameters=[OpenApiParameter(name="status", type=str, required=False)],
        responses={200: ApplicationSerializer(many=True)},
    )
    def get(self, request):
        qs = _scoped_applications_queryset(request)
        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)
        return Response(ApplicationSerializer(qs, many=True).data, status=status.HTTP_200_OK)


class ApplicationStatusUpdateView(APIView):
    """Transition an application status with audit reason & history."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "candidates.update"

    @extend_schema(
        tags=["Applications"],
        summary="Update application status with reason",
        request=ApplicationStatusUpdateSerializer,
        responses={200: ApplicationSerializer},
    )
    def patch(self, request, application_id):
        app = get_object_or_404(_scoped_applications_queryset(request), id=application_id)
        serializer = ApplicationStatusUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = transition_application_status(
            application=app,
            to_status=serializer.validated_data["status"],
            actor=request.user,
            reason=serializer.validated_data.get("reason", ""),
            request=request,
        )
        return Response(ApplicationSerializer(updated).data, status=status.HTTP_200_OK)


class StaffReferralApplicationView(APIView):
    """Submit a staff referral application with CV upload & duplicate detection."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "candidates.create"
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        tags=["Applications"],
        summary="Submit employee referral application for a job",
        request=StaffReferralCreateSerializer,
        responses={201: ApplicationSerializer},
    )
    def post(self, request, job_id):
        job = get_object_or_404(_scoped_jobs_queryset(request), id=job_id)
        serializer = StaffReferralCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            app = submit_application(
                job=job,
                full_name=data["full_name"],
                email=data["email"],
                phone=data["phone"],
                source_code="referral",
                consent_accepted=True,
                cv_file=data.get("cv_file"),
                referral_name=data.get("referral_name") or request.user.full_name,
                notes=data.get("notes", ""),
                actor_user=request.user,
                require_open_job=False,
                request=request,
            )
        except DuplicateJobApplicationError as dup:
            return Response(
                {
                    "detail": dup.reason,
                    "candidate_id": str(dup.candidate.id),
                    "application_id": str(dup.existing_application.id),
                },
                status=status.HTTP_409_CONFLICT,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(ApplicationSerializer(app).data, status=status.HTTP_201_CREATED)


class BulkCVUploadView(APIView):
    """Recruiter/HR bulk CV upload endpoint creating applications with duplicate checks."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "candidates.create"
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        tags=["Applications"],
        summary="Bulk upload CV files for a job requisition",
        request={
            "multipart/form-data": {
                "type": "object",
                "properties": {
                    "files": {
                        "type": "array",
                        "items": {"type": "string", "format": "binary"},
                    },
                    "candidates_meta": {"type": "string"},
                },
            }
        },
        responses={
            200: {
                "type": "object",
                "properties": {
                    "created_count": {"type": "integer"},
                    "duplicate_linked_count": {"type": "integer"},
                    "skipped_count": {"type": "integer"},
                    "results": {"type": "array", "items": {"type": "object"}},
                },
            }
        },
    )
    def post(self, request, job_id):
        job = get_object_or_404(_scoped_jobs_queryset(request), id=job_id)
        files = request.FILES.getlist("files")
        if not files:
            return Response(
                {"detail": "Upload at least one PDF/DOCX/DOC CV file under 'files'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        meta_raw = request.data.get("candidates_meta", "[]")
        try:
            meta_list = json.loads(meta_raw) if isinstance(meta_raw, str) else meta_raw
        except json.JSONDecodeError:
            meta_list = []

        results = []
        created_count = 0
        dup_linked_count = 0
        skipped_count = 0

        for idx, cv_file in enumerate(files):
            meta = meta_list[idx] if idx < len(meta_list) and isinstance(meta_list[idx], dict) else {}  # noqa: E501
            stem = Path(cv_file.name).stem.replace("_", " ").replace("-", " ").strip()
            fallback_slug = re_slug(stem) or f"candidate-{idx + 1}"
            email = (meta.get("email") or f"{fallback_slug}@bulk-import.example.test").strip()
            full_name = (meta.get("full_name") or stem or f"Bulk Candidate {idx + 1}").strip()
            phone = (meta.get("phone") or "").strip()

            try:
                app = submit_application(
                    job=job,
                    full_name=full_name,
                    email=email,
                    phone=phone,
                    source_code="bulk_upload",
                    consent_accepted=True,
                    cv_file=cv_file,
                    actor_user=request.user,
                    require_open_job=False,
                    request=request,
                )
                created_count += 1
                if app.duplicate_detected:
                    dup_linked_count += 1
                results.append(
                    {
                        "filename": cv_file.name,
                        "status": "created",
                        "application_id": str(app.id),
                        "candidate_id": str(app.candidate_id),
                        "duplicate_detected": app.duplicate_detected,
                    }
                )
            except DuplicateJobApplicationError as dup:
                skipped_count += 1
                results.append(
                    {
                        "filename": cv_file.name,
                        "status": "duplicate_same_job",
                        "detail": dup.reason,
                        "candidate_id": str(dup.candidate.id),
                        "application_id": str(dup.existing_application.id),
                    }
                )
            except DjangoValidationError as exc:
                skipped_count += 1
                results.append(
                    {
                        "filename": cv_file.name,
                        "status": "rejected",
                        "detail": "; ".join(exc.messages),
                    }
                )

        return Response(
            {
                "created_count": created_count,
                "duplicate_linked_count": dup_linked_count,
                "skipped_count": skipped_count,
                "results": results,
            },
            status=status.HTTP_200_OK,
        )


def re_slug(text: str) -> str:
    return "".join(ch.lower() if ch.isalnum() else "." for ch in text).strip(".")[:48]


class ApplicationCVDownloadView(APIView):
    """Authorized private CV download + short-lived signed download link generator."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "candidates.read"

    @extend_schema(
        tags=["Applications"],
        summary="Download or issue short-lived signed URL for private CV",
        parameters=[
            OpenApiParameter(name="issue_link", type=bool, required=False),
            OpenApiParameter(name="token", type=str, required=False),
        ],
        responses={200: {"type": "string", "format": "binary"}},
    )
    def get(self, request, application_id):
        app = get_object_or_404(_scoped_applications_queryset(request), id=application_id)
        if not app.cv_file_path:
            return Response({"detail": "No CV uploaded for this application."}, status=404)

        if request.query_params.get("issue_link") in {"1", "true", "yes"}:
            signed = issue_cv_download_token(
                company_id=str(request.user.company_id),
                application_id=str(app.id),
                user_id=str(request.user.id),
            )
            return Response(
                {
                    "download_url": f"/api/v1/applications/{app.id}/cv/?token={signed}",
                    "expires_in_seconds": 300,
                },
                status=status.HTTP_200_OK,
            )

        token = request.query_params.get("token")
        if token is not None and not verify_cv_download_token(
            token,
            company_id=str(request.user.company_id),
            application_id=str(app.id),
            user_id=str(request.user.id),
        ):
            return Response({"detail": "Download token expired or invalid."}, status=403)

        try:
            raw_bytes = read_cv_bytes(
                company_id=str(request.user.company_id),
                relative_path=app.cv_file_path,
            )
        except PermissionError:
            return Response({"detail": "Forbidden."}, status=403)
        except FileNotFoundError:
            return Response({"detail": "CV file missing."}, status=404)

        record_audit_event(
            company=request.user.company,
            actor_user=request.user,
            action="cv.downloaded",
            module="applications",
            target_type="Application",
            target_id=str(app.id),
            request=request,
        )
        response = HttpResponse(raw_bytes, content_type=app.cv_content_type or "application/pdf")
        response["Content-Disposition"] = (
            f'attachment; filename="{app.cv_original_filename or "candidate_cv.pdf"}"'
        )
        response["X-Content-Type-Options"] = "nosniff"
        return response


class EmailApplicationIngestionView(APIView):
    """Idempotent application-email ingestion endpoint (Naukri/LinkedIn/Indeed email flow)."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "jobs.create"
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    @extend_schema(
        tags=["Ingestion & Feeds"],
        summary="Ingest application email into open job requisition (idempotent)",
        request=EmailIngestionRequestSerializer,
        responses={200: EmailIngestionRecordSerializer},
    )
    def post(self, request):
        serializer = EmailIngestionRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        record, _is_dup = ingest_application_email(
            company=request.user.company,
            message_id=data["message_id"],
            sender_email=data["sender_email"],
            sender_name=data.get("sender_name", ""),
            subject=data["subject"],
            phone=data.get("phone", ""),
            job_slug=data.get("job_slug", ""),
            cv_file=data.get("cv_file"),
            actor_user=request.user,
            request=request,
        )
        return Response(EmailIngestionRecordSerializer(record).data, status=status.HTTP_200_OK)


class PublicCareerJobsListView(APIView):
    """Public career page job listing (strictly Open + publish_to_career_page=True)."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        tags=["Public Career Portal"],
        summary="List open jobs on company career page",
        responses={200: PublicJobSerializer(many=True)},
        auth=[],
    )
    def get(self, request, company_slug):
        company = get_object_or_404(Company, slug=company_slug, is_active=True)
        jobs = (
            Job.objects.filter(
                company=company,
                status=JobStatus.OPEN,
                publish_to_career_page=True,
            )
            .select_related("company")
            .prefetch_related("rounds")
            .order_by("-published_at", "-created_at")
        )
        return Response(PublicJobSerializer(jobs, many=True).data, status=status.HTTP_200_OK)


class PublicCareerJobDetailView(APIView):
    """Public open job detail page."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        tags=["Public Career Portal"],
        summary="Get public open job details",
        responses={200: PublicJobSerializer},
        auth=[],
    )
    def get(self, request, company_slug, job_slug):
        company = get_object_or_404(Company, slug=company_slug, is_active=True)
        job = get_object_or_404(
            Job.objects.select_related("company").prefetch_related("rounds"),
            company=company,
            slug=job_slug,
            status=JobStatus.OPEN,
            publish_to_career_page=True,
        )
        return Response(PublicJobSerializer(job).data, status=status.HTTP_200_OK)


class PublicCareerApplyView(APIView):
    """Public career page job application with CV upload, +91 normalization & duplicate check."""

    permission_classes = [AllowAny]
    authentication_classes = []
    parser_classes = [MultiPartParser, FormParser]
    throttle_scope = "anon"

    @extend_schema(
        tags=["Public Career Portal"],
        summary="Apply to an open job on company career page",
        request=PublicApplicationCreateSerializer,
        responses={201: ApplicationSerializer},
        auth=[],
    )
    def post(self, request, company_slug, job_slug):
        company = get_object_or_404(Company, slug=company_slug, is_active=True)
        job = get_object_or_404(
            Job,
            company=company,
            slug=job_slug,
            status=JobStatus.OPEN,
            publish_to_career_page=True,
        )
        serializer = PublicApplicationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            app = submit_application(
                job=job,
                full_name=data["full_name"],
                email=data["email"],
                phone=data["phone"],
                source_code=data.get("source_code", "career_page"),
                consent_accepted=data["consent_accepted"],
                cv_file=data.get("cv_file"),
                referral_name=data.get("referral_name", ""),
                notes=data.get("notes", ""),
                require_open_job=True,
                request=request,
            )
        except DuplicateJobApplicationError as dup:
            return Response(
                {
                    "detail": dup.reason,
                    "candidate_id": str(dup.candidate.id),
                    "application_id": str(dup.existing_application.id),
                },
                status=status.HTTP_409_CONFLICT,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)

        resp_payload = ApplicationSerializer(app).data
        raw_pw = (data.get("password") or "").strip()
        if raw_pw:
            from apps.accounts.models import PortalType
            from apps.accounts.serializers import AuthenticatedUserSerializer
            from apps.accounts.services import register_candidate_account
            from apps.accounts.tokens import issue_portal_tokens

            user, _err = register_candidate_account(
                company=company,
                email=data["email"],
                full_name=data["full_name"],
                password=raw_pw,
                phone=data["phone"],
                consent_accepted=data["consent_accepted"],
                request=request,
            )
            if user is not None:
                tokens = issue_portal_tokens(user, PortalType.CANDIDATE)
                resp_payload["auth"] = {
                    **tokens,
                    "portal_scope": PortalType.CANDIDATE,
                    "user": AuthenticatedUserSerializer(user).data,
                }
        return Response(resp_payload, status=status.HTTP_201_CREATED)


class PublicJobFeedJSONView(APIView):
    """Job portal JSON feed for Naukri / LinkedIn / Indeed MVP syndication."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        tags=["Ingestion & Feeds"],
        summary="Public JSON job syndication feed for external job portals",
        responses={200: PublicJobSerializer(many=True)},
        auth=[],
    )
    def get(self, request, company_slug):
        company = get_object_or_404(Company, slug=company_slug, is_active=True)
        jobs = (
            Job.objects.filter(
                company=company,
                status=JobStatus.OPEN,
                publish_to_job_feeds=True,
            )
            .select_related("company")
            .prefetch_related("rounds")
        )
        return Response(PublicJobSerializer(jobs, many=True).data, status=status.HTTP_200_OK)


class PublicJobFeedXMLView(APIView):
    """Job portal XML feed (Indeed/Naukri style XML syndication)."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        tags=["Ingestion & Feeds"],
        summary="Public XML job syndication feed",
        responses={200: {"type": "string"}},
        auth=[],
    )
    def get(self, request, company_slug):
        company = get_object_or_404(Company, slug=company_slug, is_active=True)
        jobs = Job.objects.filter(
            company=company,
            status=JobStatus.OPEN,
            publish_to_job_feeds=True,
        ).order_by("-published_at")
        root = ET.Element("source")
        ET.SubElement(root, "publisher").text = company.name
        for job in jobs:
            node = ET.SubElement(root, "job")
            ET.SubElement(node, "referencenumber").text = str(job.id)
            ET.SubElement(node, "slug").text = job.slug
            ET.SubElement(node, "title").text = job.title
            ET.SubElement(node, "location").text = job.location
            ET.SubElement(node, "salary_min_inr").text = str(job.salary_min_inr)
            ET.SubElement(node, "salary_max_inr").text = str(job.salary_max_inr)
            ET.SubElement(node, "description").text = job.description
        xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        return HttpResponse(xml_bytes, content_type="application/xml; charset=utf-8")


class ClientPortalJobsListView(APIView):
    """Agency client portal: view own company agency jobs (strictly IsClientPortalUser)."""

    permission_classes = [IsClientPortalUser]

    @extend_schema(
        tags=["Client Portal"],
        summary="List agency jobs visible in Client Portal",
        responses={200: JobSerializer(many=True)},
    )
    def get(self, request):
        jobs = (
            Job.objects.filter(company_id=request.user.company_id, is_agency_job=True)
            .select_related("created_by", "approved_by")
            .prefetch_related("rounds", "status_history__changed_by")
            .annotate(applications_count=Count("applications"))
        )
        return Response(JobSerializer(jobs, many=True).data, status=status.HTTP_200_OK)


class ClientPortalJobApproveView(APIView):
    """Agency client approves a pending_approval agency job post for publishing."""

    permission_classes = [IsClientPortalUser]

    @extend_schema(
        tags=["Client Portal"],
        summary="Approve pending agency job post from Client Portal",
        request=JobApproveSerializer,
        responses={200: JobSerializer},
    )
    def post(self, request, job_id):
        job = get_object_or_404(
            Job,
            id=job_id,
            company_id=request.user.company_id,
            is_agency_job=True,
        )
        serializer = JobApproveSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        try:
            updated = transition_job_status(
                job=job,
                to_status=JobStatus.OPEN,
                actor=request.user,
                reason=serializer.validated_data.get("reason", "Approved by client"),
                approve_and_publish=True,
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(JobSerializer(updated).data, status=status.HTTP_200_OK)


class CandidatePortalApplicationsView(APIView):
    """Candidate portal: view own applications within current company."""

    permission_classes = [IsCandidatePortalUser]

    @extend_schema(
        tags=["Candidate Portal"],
        summary="List authenticated candidate's own applications",
        responses={200: ApplicationSerializer(many=True)},
    )
    def get(self, request):
        from apps.candidates.models import Candidate

        apps = (
            Application.objects.filter(
                Candidate.owner_q(request.user),
                company_id=request.user.company_id,
            )
            .select_related("job", "candidate", "source")
            .prefetch_related("status_history__changed_by")
            .order_by("-created_at")
        )
        return Response(ApplicationSerializer(apps, many=True).data, status=status.HTTP_200_OK)
