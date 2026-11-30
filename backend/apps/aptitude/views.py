"""API views for M4 Question Bank, Aptitude Tests, Proctoring Evidence & Reviews."""

from __future__ import annotations

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.aptitude.models import AptitudeTest, ProctoringViolation, Question, TestAttempt
from apps.aptitude.serializers import (
    AptitudeInviteSerializer,
    AptitudeTestSerializer,
    AttemptAnswerSerializer,
    AttemptStartSerializer,
    CandidateAttemptSerializer,
    ProctoringReviewSerializer,
    QuestionBulkImportSerializer,
    QuestionSerializer,
    TestAttemptStaffSerializer,
    ViolationReportSerializer,
)
from apps.aptitude.services import (
    bulk_import_questions,
    invite_candidate_to_aptitude,
    record_proctoring_violation,
    review_proctored_attempt,
    save_aptitude_answer,
    start_aptitude_attempt,
    submit_aptitude_attempt,
)
from apps.aptitude.storage import (
    issue_proctoring_download_token,
    read_proctoring_bytes,
    verify_proctoring_download_token,
)
from apps.jobs.models import Application, Job
from apps.rbac.permissions import HasDynamicRBACPermission, IsCandidatePortalUser
from apps.tenants.services import record_audit_event


def _scoped_tests_queryset(request):
    qs = (
        AptitudeTest.objects.filter(company_id=request.user.company_id)
        .select_related("job", "created_by")
        .annotate(attempts_count=Count("attempts"))
        .order_by("-created_at")
    )
    scope = getattr(request, "rbac_scope", "all")
    if scope == "own":
        qs = qs.filter(Q(created_by=request.user) | Q(job__created_by=request.user))
    elif scope == "team" and request.user.department:
        qs = qs.filter(job__created_by__department=request.user.department)
    return qs


def _scoped_attempts_queryset(request):
    qs = (
        TestAttempt.objects.filter(company_id=request.user.company_id)
        .select_related("test", "test__job", "application", "candidate", "reviewed_by", "company")
        .prefetch_related("violations", "answers__question")
        .order_by("-created_at")
    )
    scope = getattr(request, "rbac_scope", "own")
    if scope == "own":
        qs = qs.filter(Q(test__job__created_by=request.user) | Q(invited_by=request.user))
    elif scope == "team" and request.user.department:
        qs = qs.filter(test__job__created_by__department=request.user.department)
    return qs


def _candidate_attempts_queryset(request):
    return (
        TestAttempt.objects.filter(company_id=request.user.company_id)
        .filter(
            Q(candidate__portal_user=request.user)
            | Q(candidate__email__iexact=request.user.email)
        )
        .select_related("test", "test__job", "candidate", "company", "company__settings")
        .prefetch_related("violations", "answers")
        .order_by("-created_at")
    )


class QuestionListCreateView(APIView):
    """List or create company question-bank items."""

    permission_classes = [HasDynamicRBACPermission]
    permission_map = {
        "GET": "aptitude.read",
        "POST": "aptitude.create",
    }

    @extend_schema(
        tags=["Aptitude & Proctoring"],
        summary="List company aptitude question bank items",
        parameters=[
            OpenApiParameter(name="difficulty", type=str, required=False),
            OpenApiParameter(name="topic", type=str, required=False),
        ],
        responses={200: QuestionSerializer(many=True)},
    )
    def get(self, request):
        qs = Question.objects.filter(company_id=request.user.company_id, is_active=True)
        diff = (request.query_params.get("difficulty") or "").strip().lower()
        topic = (request.query_params.get("topic") or "").strip()
        if diff:
            qs = qs.filter(difficulty=diff)
        if topic:
            qs = qs.filter(topic__icontains=topic)
        return Response(QuestionSerializer(qs[:200], many=True).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Aptitude & Proctoring"],
        summary="Add MCQ item to question bank",
        request=QuestionSerializer,
        responses={201: QuestionSerializer},
    )
    def post(self, request):
        serializer = QuestionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        q = Question(
            company=request.user.company,
            created_by=request.user,
            **data,
        )
        try:
            q.full_clean()
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        q.save()
        record_audit_event(
            company=request.user.company,
            actor_user=request.user,
            action="aptitude.question_created",
            module="aptitude",
            target_type="Question",
            target_id=str(q.id),
            request=request,
        )
        return Response(QuestionSerializer(q).data, status=status.HTTP_201_CREATED)


class QuestionBulkImportView(APIView):
    """Bulk import MCQs via JSON list or CSV text."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "aptitude.create"

    @extend_schema(
        tags=["Aptitude & Proctoring"],
        summary="Bulk import aptitude questions (JSON or CSV)",
        request=QuestionBulkImportSerializer,
        responses={201: QuestionSerializer(many=True)},
    )
    def post(self, request):
        serializer = QuestionBulkImportSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            created = bulk_import_questions(
                company=request.user.company,
                created_by=request.user,
                items=data.get("items"),
                csv_text=data.get("csv_text", ""),
            )
        except (DjangoValidationError, ValueError, TypeError) as exc:
            detail = exc.messages if hasattr(exc, "messages") else str(exc)
            return Response({"detail": detail}, status=status.HTTP_400_BAD_REQUEST)
        return Response(QuestionSerializer(created, many=True).data, status=status.HTTP_201_CREATED)


class QuestionDetailView(APIView):
    """Update or deactivate a question bank item strictly within company_id."""

    permission_classes = [HasDynamicRBACPermission]
    permission_map = {
        "GET": "aptitude.read",
        "PATCH": "aptitude.update",
        "DELETE": "aptitude.delete",
    }

    @extend_schema(
        tags=["Aptitude & Proctoring"],
        summary="Get question detail",
        responses={200: QuestionSerializer},
    )
    def get(self, request, question_id):
        q = get_object_or_404(Question, id=question_id, company_id=request.user.company_id)
        return Response(QuestionSerializer(q).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Aptitude & Proctoring"],
        summary="Update question item",
        request=QuestionSerializer,
        responses={200: QuestionSerializer},
    )
    def patch(self, request, question_id):
        q = get_object_or_404(Question, id=question_id, company_id=request.user.company_id)
        serializer = QuestionSerializer(q, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        for k, v in serializer.validated_data.items():
            setattr(q, k, v)
        q.full_clean()
        q.save()
        return Response(QuestionSerializer(q).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Aptitude & Proctoring"],
        summary="Deactivate question item",
        responses={204: None},
    )
    def delete(self, request, question_id):
        q = get_object_or_404(Question, id=question_id, company_id=request.user.company_id)
        q.is_active = False
        q.save(update_fields=["is_active", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class AptitudeTestListCreateView(APIView):
    """List or create company aptitude test templates linked to a Job."""

    permission_classes = [HasDynamicRBACPermission]
    permission_map = {
        "GET": "aptitude.read",
        "POST": "aptitude.create",
    }

    @extend_schema(
        tags=["Aptitude & Proctoring"],
        summary="List company aptitude tests",
        parameters=[OpenApiParameter(name="job_id", type=str, required=False)],
        responses={200: AptitudeTestSerializer(many=True)},
    )
    def get(self, request):
        qs = _scoped_tests_queryset(request)
        job_id = (request.query_params.get("job_id") or "").strip()
        if job_id:
            qs = qs.filter(job_id=job_id)
        return Response(AptitudeTestSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Aptitude & Proctoring"],
        summary="Build a new job-linked aptitude test",
        request=AptitudeTestSerializer,
        responses={201: AptitudeTestSerializer},
    )
    def post(self, request):
        serializer = AptitudeTestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        job = get_object_or_404(Job, id=data.pop("job_id"), company_id=request.user.company_id)
        test_obj = AptitudeTest(
            company=request.user.company,
            job=job,
            created_by=request.user,
            **data,
        )
        try:
            test_obj.full_clean()
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        test_obj.save()
        record_audit_event(
            company=request.user.company,
            actor_user=request.user,
            action="aptitude.test_created",
            module="aptitude",
            target_type="AptitudeTest",
            target_id=str(test_obj.id),
            metadata={"job_id": str(job.id)},
            request=request,
        )
        refreshed = _scoped_tests_queryset(request).get(id=test_obj.id)
        return Response(AptitudeTestSerializer(refreshed).data, status=status.HTTP_201_CREATED)


class AptitudeTestInviteView(APIView):
    """Invite an eligible candidate application to take a randomized aptitude test."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "aptitude.create"

    @extend_schema(
        tags=["Aptitude & Proctoring"],
        summary="Send aptitude test invite with randomized paper and expiry",
        request=AptitudeInviteSerializer,
        responses={201: TestAttemptStaffSerializer},
    )
    def post(self, request, test_id):
        test_obj = get_object_or_404(
            AptitudeTest.objects.select_related("job", "company"),
            id=test_id,
            company_id=request.user.company_id,
        )
        serializer = AptitudeInviteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        application = get_object_or_404(
            Application.objects.select_related("candidate", "job", "company"),
            id=serializer.validated_data["application_id"],
            company_id=request.user.company_id,
        )
        try:
            attempt = invite_candidate_to_aptitude(
                test=test_obj,
                application=application,
                actor_user=request.user,
                validity_hours=serializer.validated_data.get("validity_hours"),
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        refreshed = (
            TestAttempt.objects.filter(id=attempt.id)
            .select_related("test", "test__job", "application", "candidate", "reviewed_by", "company")  # noqa: E501
            .prefetch_related("violations", "answers__question")
            .get()
        )
        return Response(TestAttemptStaffSerializer(refreshed).data, status=status.HTTP_201_CREATED)


class ProctoringAttemptListView(APIView):
    """List aptitude attempts & flagged proctoring reports for staff review."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "proctoring.read"

    @extend_schema(
        tags=["Aptitude & Proctoring"],
        summary="List company aptitude attempts and proctoring flags",
        parameters=[
            OpenApiParameter(name="flagged_only", type=bool, required=False),
            OpenApiParameter(name="status", type=str, required=False),
        ],
        responses={200: TestAttemptStaffSerializer(many=True)},
    )
    def get(self, request):
        qs = _scoped_attempts_queryset(request)
        if request.query_params.get("flagged_only") in {"1", "true", "yes"}:
            qs = qs.filter(is_flagged=True)
        status_f = (request.query_params.get("status") or "").strip()
        if status_f:
            qs = qs.filter(status=status_f)
        return Response(TestAttemptStaffSerializer(qs[:100], many=True).data, status=200)


class ProctoringAttemptDetailView(APIView):
    """Detailed aptitude & proctoring report (question times, violations, integrity score)."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "proctoring.read"

    @extend_schema(
        tags=["Aptitude & Proctoring"],
        summary="Get full aptitude score & proctoring timeline report",
        responses={200: TestAttemptStaffSerializer},
    )
    def get(self, request, attempt_id):
        attempt = get_object_or_404(_scoped_attempts_queryset(request), id=attempt_id)
        return Response(TestAttemptStaffSerializer(attempt).data, status=200)


class ProctoringAttemptReviewView(APIView):
    """Recruiter/HR final review decision (Valid or Malpractice) with mandatory written reason."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "proctoring.review"

    @extend_schema(
        tags=["Aptitude & Proctoring"],
        summary="Submit recruiter integrity review decision (Valid or Malpractice)",
        request=ProctoringReviewSerializer,
        responses={200: TestAttemptStaffSerializer},
    )
    def post(self, request, attempt_id):
        attempt = get_object_or_404(_scoped_attempts_queryset(request), id=attempt_id)
        serializer = ProctoringReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            review_proctored_attempt(
                attempt=attempt,
                decision=serializer.validated_data["decision"],
                reason=serializer.validated_data.get("reason", ""),
                actor_user=request.user,
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        refreshed = _scoped_attempts_queryset(request).get(id=attempt.id)
        return Response(TestAttemptStaffSerializer(refreshed).data, status=status.HTTP_200_OK)


class ProctoringViolationEvidenceView(APIView):
    """Authorized private proctoring clip/screenshot retrieval with short-lived signed URL."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "proctoring.read"

    @extend_schema(
        tags=["Aptitude & Proctoring"],
        summary="Download or issue short-lived URL for private proctoring clip/screenshot",
        parameters=[
            OpenApiParameter(name="issue_link", type=bool, required=False),
            OpenApiParameter(name="token", type=str, required=False),
        ],
        responses={200: {"type": "string", "format": "binary"}},
    )
    def get(self, request, violation_id):
        violation = get_object_or_404(
            ProctoringViolation.objects.select_related("attempt", "attempt__test__job"),
            id=violation_id,
            company_id=request.user.company_id,
        )
        # Enforce scope ownership on the parent attempt
        _ = get_object_or_404(_scoped_attempts_queryset(request), id=violation.attempt_id)
        if not violation.evidence_file_path:
            return Response({"detail": "No binary clip/screenshot saved for this event."}, status=404)  # noqa: E501

        if request.query_params.get("issue_link") in {"1", "true", "yes"}:
            signed = issue_proctoring_download_token(
                company_id=str(request.user.company_id),
                violation_id=str(violation.id),
                user_id=str(request.user.id),
            )
            return Response(
                {
                    "download_url": (
                        f"/api/v1/proctoring/violations/{violation.id}/evidence/?token={signed}"
                    ),
                    "expires_in_seconds": 300,
                },
                status=status.HTTP_200_OK,
            )

        token = request.query_params.get("token")
        if token is not None and not verify_proctoring_download_token(
            token,
            company_id=str(request.user.company_id),
            violation_id=str(violation.id),
            user_id=str(request.user.id),
        ):
            return Response({"detail": "Evidence download token expired or invalid."}, status=403)

        try:
            raw = read_proctoring_bytes(
                company_id=str(request.user.company_id),
                relative_path=violation.evidence_file_path,
            )
        except PermissionError:
            return Response({"detail": "Cross-tenant evidence read forbidden."}, status=403)
        except FileNotFoundError:
            return Response({"detail": "Proctoring evidence file missing."}, status=404)

        record_audit_event(
            company=request.user.company,
            actor_user=request.user,
            action="proctoring.evidence_viewed",
            module="proctoring",
            target_type="ProctoringViolation",
            target_id=str(violation.id),
            request=request,
        )
        resp = HttpResponse(raw, content_type=violation.evidence_content_type or "image/png")
        resp["Content-Disposition"] = f'inline; filename="violation_{violation.strike_number}.png"'
        return resp


class CandidateAttemptListView(APIView):
    """List aptitude test invitations & scores belonging strictly to the signed-in candidate."""

    permission_classes = [IsCandidatePortalUser]

    @extend_schema(
        tags=["Candidate Portal"],
        summary="List signed-in candidate aptitude test invitations and results",
        responses={200: CandidateAttemptSerializer(many=True)},
    )
    def get(self, request):
        qs = _candidate_attempts_queryset(request)
        return Response(CandidateAttemptSerializer(qs, many=True).data, status=status.HTTP_200_OK)


class CandidateAttemptDetailView(APIView):
    """Retrieve single candidate aptitude attempt cleanly without leaking answer keys."""

    permission_classes = [IsCandidatePortalUser]

    @extend_schema(
        tags=["Candidate Portal"],
        summary="Get signed-in candidate aptitude attempt",
        responses={200: CandidateAttemptSerializer},
    )
    def get(self, request, attempt_id):
        attempt = get_object_or_404(_candidate_attempts_queryset(request), id=attempt_id)
        return Response(CandidateAttemptSerializer(attempt).data, status=status.HTTP_200_OK)


class CandidateAttemptStartView(APIView):
    """Validate camera/mic/screen-share/ID-check/DPDP consent and unlock question paper."""

    permission_classes = [IsCandidatePortalUser]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    @extend_schema(
        tags=["Candidate Portal"],
        summary="Complete mandatory device/ID/consent gates and start proctored test",
        request=AttemptStartSerializer,
        responses={200: CandidateAttemptSerializer},
    )
    def post(self, request, attempt_id):
        attempt = get_object_or_404(_candidate_attempts_queryset(request), id=attempt_id)
        serializer = AttemptStartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        try:
            start_aptitude_attempt(
                attempt=attempt,
                camera_ready=d["camera_ready"],
                microphone_ready=d["microphone_ready"],
                screen_share_ready=d["screen_share_ready"],
                id_photo_checked=d["id_photo_checked"],
                rules_accepted=d["rules_accepted"],
                recording_consent_accepted=d["recording_consent_accepted"],
                id_photo_file=d.get("id_photo_file"),
                actor_user=request.user,
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        refreshed = _candidate_attempts_queryset(request).get(id=attempt.id)
        return Response(CandidateAttemptSerializer(refreshed).data, status=status.HTTP_200_OK)


class CandidateAttemptAnswerView(APIView):
    """Save candidate answer and per-question timing while attempt is in progress."""

    permission_classes = [IsCandidatePortalUser]

    @extend_schema(
        tags=["Candidate Portal"],
        summary="Save candidate answer for one question",
        request=AttemptAnswerSerializer,
        responses={200: {"type": "object"}},
    )
    def post(self, request, attempt_id):
        attempt = get_object_or_404(_candidate_attempts_queryset(request), id=attempt_id)
        serializer = AttemptAnswerSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        try:
            ans = save_aptitude_answer(
                attempt=attempt,
                question_id=str(d["question_id"]),
                selected_option_index=d["selected_option_index"],
                time_spent_seconds=d["time_spent_seconds"],
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {
                "question_id": str(ans.question_id),
                "selected_option_index": ans.selected_option_index,
                "time_spent_seconds": ans.time_spent_seconds,
            },
            status=status.HTTP_200_OK,
        )


class CandidateAttemptViolationView(APIView):
    """Record proctoring violation & 10s clip/screenshot; enforces 3-strike policy."""

    permission_classes = [IsCandidatePortalUser]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    @extend_schema(
        tags=["Candidate Portal"],
        summary="Log browser proctoring violation + clip/screenshot",
        request=ViolationReportSerializer,
        responses={200: {"type": "object"}},
    )
    def post(self, request, attempt_id):
        attempt = get_object_or_404(_candidate_attempts_queryset(request), id=attempt_id)
        serializer = ViolationReportSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        try:
            res = record_proctoring_violation(
                attempt=attempt,
                violation_type=d["violation_type"],
                evidence_type=d["evidence_type"],
                evidence_file=d.get("evidence_file"),
                details=d.get("details", ""),
                actor_user=request.user,
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        refreshed = _candidate_attempts_queryset(request).get(id=attempt.id)
        return Response(
            {
                "warning_banner": res["warning_banner"],
                "attempt": CandidateAttemptSerializer(refreshed).data,
            },
            status=status.HTTP_200_OK,
        )


class CandidateAttemptSubmitView(APIView):
    """Finalize candidate aptitude test & evaluate pass/review transition."""

    permission_classes = [IsCandidatePortalUser]

    @extend_schema(
        tags=["Candidate Portal"],
        summary="Submit completed aptitude test for grading",
        request=None,
        responses={200: CandidateAttemptSerializer},
    )
    def post(self, request, attempt_id):
        attempt = get_object_or_404(_candidate_attempts_queryset(request), id=attempt_id)
        try:
            submit_aptitude_attempt(attempt=attempt, actor_user=request.user, request=request)
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        refreshed = _candidate_attempts_queryset(request).get(id=attempt.id)
        return Response(CandidateAttemptSerializer(refreshed).data, status=status.HTTP_200_OK)
