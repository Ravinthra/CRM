"""REST API views for M6 Round 2 Coding & Practical Assessments."""

from __future__ import annotations

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import PortalType, User
from apps.assessments.models import (
    AssessmentAttempt,
    CodingProblem,
    RoleAssessment,
)
from apps.assessments.serializers import (
    AssessmentAssignSerializer,
    AssessmentAttemptCandidateSerializer,
    AssessmentAttemptStaffSerializer,
    CandidateIntegrityEventSerializer,
    CandidateRunSampleSerializer,
    CandidateStartAttemptSerializer,
    CandidateSubmitAssessmentSerializer,
    CodeSubmissionCandidateSerializer,
    CodingProblemCreateSerializer,
    CodingProblemStaffSerializer,
    RoleAssessmentCreateSerializer,
    RoleAssessmentSerializer,
    StaffAttemptReviewUpdateSerializer,
)
from apps.assessments.services import (
    assign_round2_assessment,
    candidate_assessments_queryset_for_user,
    create_coding_problem_with_cases,
    create_role_assessment,
    record_round2_integrity_event,
    run_round2_sample_tests,
    save_round2_reviewer_notes,
    start_round2_attempt,
    submit_round2_assessment,
)
from apps.jobs.models import Application, Job
from apps.rbac.permissions import HasDynamicRBACPermission, IsCandidatePortalUser


def _scoped_attempts_queryset(request):
    qs = (
        AssessmentAttempt.objects.filter(company_id=request.user.company_id)
        .select_related(
            "assessment",
            "job",
            "candidate",
            "application",
            "invited_by",
            "assigned_reviewer",
            "reviewed_by",
        )
        .prefetch_related("submissions__execution_results", "submissions__plagiarism_findings")
        .order_by("-created_at")
    )
    scope = getattr(request, "rbac_scope", "own")
    if scope == "assigned":
        qs = qs.filter(assigned_reviewer=request.user)
    elif scope == "own":
        qs = qs.filter(
            Q(invited_by=request.user)
            | Q(application__job__created_by=request.user)
            | Q(assigned_reviewer=request.user)
        )
    elif scope == "team" and request.user.department:
        qs = qs.filter(
            Q(job__created_by__department=request.user.department)
            | Q(invited_by__department=request.user.department)
        )
    return qs


class CodingProblemListCreateView(APIView):
    """List or create company Round 2 library problems (10 role tracks x 4 task types)."""

    permission_classes = [HasDynamicRBACPermission]
    permission_map = {
        "GET": "interviews.read",
        "POST": "interviews.create",
    }

    @extend_schema(
        tags=["Round 2 Assessments"],
        summary="List role-based Round 2 coding & practical problems",
        responses={200: CodingProblemStaffSerializer(many=True)},
    )
    def get(self, request):
        qs = (
            CodingProblem.objects.filter(company_id=request.user.company_id)
            .prefetch_related("test_cases")
            .order_by("role_track", "order_index", "-created_at")
        )
        role_track = request.query_params.get("role_track")
        if role_track:
            qs = qs.filter(role_track=role_track)
        task_type = request.query_params.get("task_type")
        if task_type:
            qs = qs.filter(task_type=task_type)
        return Response(CodingProblemStaffSerializer(qs, many=True).data)

    @extend_schema(
        tags=["Round 2 Assessments"],
        summary="Create Round 2 coding/debugging/realtime/project problem with test cases",
        request=CodingProblemCreateSerializer,
        responses={201: CodingProblemStaffSerializer},
    )
    def post(self, request):
        ser = CodingProblemCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        v = ser.validated_data
        assessment = None
        if v.get("assessment_id"):
            assessment = get_object_or_404(
                RoleAssessment,
                id=v["assessment_id"],
                company_id=request.user.company_id,
            )
        try:
            problem = create_coding_problem_with_cases(
                company=request.user.company,
                actor_user=request.user,
                assessment=assessment,
                role_track=v["role_track"],
                task_type=v["task_type"],
                title=v["title"],
                prompt=v["prompt"],
                language=v["language"],
                starter_code=v.get("starter_code", ""),
                reference_solution=v.get("reference_solution", ""),
                expected_project_keywords=v.get("expected_project_keywords", []),
                max_marks=v["max_marks"],
                test_cases_data=v.get("test_cases", []),
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(CodingProblemStaffSerializer(problem).data, status=status.HTTP_201_CREATED)


class RoleAssessmentListCreateView(APIView):
    """List or create Role-based Round 2 assessment blueprints."""

    permission_classes = [HasDynamicRBACPermission]
    permission_map = {
        "GET": "interviews.read",
        "POST": "interviews.create",
    }

    @extend_schema(
        tags=["Round 2 Assessments"],
        summary="List company Round 2 assessment templates by role",
        responses={200: RoleAssessmentSerializer(many=True)},
    )
    def get(self, request):
        qs = (
            RoleAssessment.objects.filter(company_id=request.user.company_id)
            .select_related("job")
            .prefetch_related("problems__test_cases")
            .order_by("-created_at")
        )
        role_track = request.query_params.get("role_track")
        if role_track:
            qs = qs.filter(role_track=role_track)
        return Response(RoleAssessmentSerializer(qs, many=True).data)

    @extend_schema(
        tags=["Round 2 Assessments"],
        summary="Create Round 2 assessment blueprint",
        request=RoleAssessmentCreateSerializer,
        responses={201: RoleAssessmentSerializer},
    )
    def post(self, request):
        ser = RoleAssessmentCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        v = ser.validated_data
        job = None
        if v.get("job_id"):
            job = get_object_or_404(Job, id=v["job_id"], company_id=request.user.company_id)
        try:
            assessment = create_role_assessment(
                company=request.user.company,
                actor_user=request.user,
                title=v["title"],
                role_track=v["role_track"],
                job=job,
                instructions=v.get("instructions", ""),
                duration_minutes=v["duration_minutes"],
                pass_mark_percent=v["pass_mark_percent"],
                problem_ids=[str(pid) for pid in v.get("problem_ids", [])],
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(RoleAssessmentSerializer(assessment).data, status=status.HTTP_201_CREATED)


class AssessmentAssignmentListCreateView(APIView):
    """List assigned Round 2 candidate attempts or assign a candidate to Round 2."""

    permission_classes = [HasDynamicRBACPermission]
    permission_map = {
        "GET": "interviews.read",
        "POST": "interviews.create",
    }

    @extend_schema(
        tags=["Round 2 Assessments"],
        summary="List Round 2 candidate attempts within RBAC scope",
        responses={200: AssessmentAttemptStaffSerializer(many=True)},
    )
    def get(self, request):
        qs = _scoped_attempts_queryset(request)
        if request.query_params.get("plagiarism_flagged") == "true":
            qs = qs.filter(plagiarism_flagged=True)
        return Response(AssessmentAttemptStaffSerializer(qs, many=True).data)

    @extend_schema(
        tags=["Round 2 Assessments"],
        summary="Invite/assign a candidate application to a Round 2 role assessment",
        request=AssessmentAssignSerializer,
        responses={201: AssessmentAttemptStaffSerializer},
    )
    def post(self, request):
        ser = AssessmentAssignSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        v = ser.validated_data
        application = get_object_or_404(
            Application,
            id=v["application_id"],
            company_id=request.user.company_id,
        )
        assessment = get_object_or_404(
            RoleAssessment,
            id=v["assessment_id"],
            company_id=request.user.company_id,
        )
        reviewer = None
        if v.get("assigned_reviewer_id"):
            reviewer = get_object_or_404(
                User,
                id=v["assigned_reviewer_id"],
                company_id=request.user.company_id,
                portal_type=PortalType.STAFF,
                is_active=True,
            )
        try:
            attempt = assign_round2_assessment(
                company=request.user.company,
                actor_user=request.user,
                application=application,
                assessment=assessment,
                assigned_reviewer=reviewer,
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        attempt = _scoped_attempts_queryset(request).filter(id=attempt.id).first() or attempt
        return Response(
            AssessmentAttemptStaffSerializer(attempt).data,
            status=status.HTTP_201_CREATED,
        )


class AssessmentAssignmentDetailView(APIView):
    """Retrieve Round 2 evaluation/plagiarism report or save human reviewer notes."""

    permission_classes = [HasDynamicRBACPermission]
    permission_map = {
        "GET": "interviews.read",
        "PATCH": "interviews.update",
    }

    @extend_schema(
        tags=["Round 2 Assessments"],
        summary="Get Round 2 submission, Judge0 execution & plagiarism report",
        responses={200: AssessmentAttemptStaffSerializer},
    )
    def get(self, request, attempt_id):
        attempt = get_object_or_404(_scoped_attempts_queryset(request), id=attempt_id)
        return Response(AssessmentAttemptStaffSerializer(attempt).data)

    @extend_schema(
        tags=["Round 2 Assessments"],
        summary="Save mandatory human reviewer notes / resolve plagiarism flag",
        request=StaffAttemptReviewUpdateSerializer,
        responses={200: AssessmentAttemptStaffSerializer},
    )
    def patch(self, request, attempt_id):
        attempt = get_object_or_404(_scoped_attempts_queryset(request), id=attempt_id)
        ser = StaffAttemptReviewUpdateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            updated = save_round2_reviewer_notes(
                attempt=attempt,
                actor_user=request.user,
                reviewer_notes=ser.validated_data["reviewer_notes"],
                clear_plagiarism_flag=ser.validated_data.get("clear_plagiarism_flag", False),
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        updated = _scoped_attempts_queryset(request).get(id=updated.id)
        return Response(AssessmentAttemptStaffSerializer(updated).data)


class CandidateAssessmentListView(APIView):
    """Candidate portal endpoint returning strictly candidate's own Round 2 assignments."""

    permission_classes = [IsCandidatePortalUser]

    @extend_schema(
        tags=["Candidate Round 2 Assessments"],
        summary="List candidate's own Round 2 coding & practical assessments",
        responses={200: AssessmentAttemptCandidateSerializer(many=True)},
    )
    def get(self, request):
        qs = candidate_assessments_queryset_for_user(request.user)
        return Response(AssessmentAttemptCandidateSerializer(qs, many=True).data)


class CandidateAssessmentDetailView(APIView):
    """Candidate portal Round 2 detail (strips hidden test cases & reference solutions)."""

    permission_classes = [IsCandidatePortalUser]

    @extend_schema(
        tags=["Candidate Round 2 Assessments"],
        summary="Get own Round 2 assessment instructions, problems, and sample tests",
        responses={200: AssessmentAttemptCandidateSerializer},
    )
    def get(self, request, attempt_id):
        attempt = get_object_or_404(candidate_assessments_queryset_for_user(request.user), id=attempt_id)  # noqa: E501
        return Response(AssessmentAttemptCandidateSerializer(attempt).data)


class CandidateAssessmentStartView(APIView):
    """Candidate accepts instructions and opens Round 2 timer & Monaco coding room."""

    permission_classes = [IsCandidatePortalUser]

    @extend_schema(
        tags=["Candidate Round 2 Assessments"],
        summary="Accept Round 2 instructions and start timer",
        request=CandidateStartAttemptSerializer,
        responses={200: AssessmentAttemptCandidateSerializer},
    )
    def post(self, request, attempt_id):
        attempt = get_object_or_404(candidate_assessments_queryset_for_user(request.user), id=attempt_id)  # noqa: E501
        ser = CandidateStartAttemptSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            updated = start_round2_attempt(
                attempt=attempt,
                actor_user=request.user,
                instructions_accepted=ser.validated_data["instructions_accepted"],
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        updated = candidate_assessments_queryset_for_user(request.user).get(id=updated.id)
        return Response(AssessmentAttemptCandidateSerializer(updated).data)


class CandidateAssessmentRunSampleView(APIView):
    """Run candidate code against visible sample test cases inside isolated Judge0 sandbox."""

    permission_classes = [IsCandidatePortalUser]

    @extend_schema(
        tags=["Candidate Round 2 Assessments"],
        summary="Execute sample test cases in isolated Judge0 sandbox",
        request=CandidateRunSampleSerializer,
        responses={200: CodeSubmissionCandidateSerializer},
    )
    def post(self, request, attempt_id):
        attempt = get_object_or_404(candidate_assessments_queryset_for_user(request.user), id=attempt_id)  # noqa: E501
        ser = CandidateRunSampleSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        v = ser.validated_data
        problem = get_object_or_404(
            CodingProblem,
            id=v["problem_id"],
            company_id=request.user.company_id,
        )
        try:
            sub = run_round2_sample_tests(
                attempt=attempt,
                problem=problem,
                actor_user=request.user,
                source_code=v["source_code"],
                language=v.get("language") or problem.language,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(CodeSubmissionCandidateSerializer(sub).data)


class CandidateAssessmentIntegrityEventView(APIView):
    """Log candidate copy/paste or tab switch integrity events during Round 2."""

    permission_classes = [IsCandidatePortalUser]

    @extend_schema(
        tags=["Candidate Round 2 Assessments"],
        summary="Log copy/paste or tab-switch telemetry during Round 2",
        request=CandidateIntegrityEventSerializer,
        responses={200: AssessmentAttemptCandidateSerializer},
    )
    def post(self, request, attempt_id):
        attempt = get_object_or_404(candidate_assessments_queryset_for_user(request.user), id=attempt_id)  # noqa: E501
        ser = CandidateIntegrityEventSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        v = ser.validated_data
        try:
            updated = record_round2_integrity_event(
                attempt=attempt,
                event_type=v["event_type"],
                problem_id=v.get("problem_id", ""),
                details=v.get("details", ""),
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        updated = candidate_assessments_queryset_for_user(request.user).get(id=updated.id)
        return Response(AssessmentAttemptCandidateSerializer(updated).data)


class CandidateAssessmentSubmitView(APIView):
    """Finalize Round 2 submission: Judge0 grading, plagiarism detection & AI report."""

    permission_classes = [IsCandidatePortalUser]

    @extend_schema(
        tags=["Candidate Round 2 Assessments"],
        summary="Submit final Round 2 coding, debugging, real-time & project solutions",
        request=CandidateSubmitAssessmentSerializer,
        responses={200: AssessmentAttemptCandidateSerializer},
    )
    def post(self, request, attempt_id):
        attempt = get_object_or_404(candidate_assessments_queryset_for_user(request.user), id=attempt_id)  # noqa: E501
        ser = CandidateSubmitAssessmentSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            updated = submit_round2_assessment(
                attempt=attempt,
                actor_user=request.user,
                solutions=ser.validated_data["solutions"],
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        updated = candidate_assessments_queryset_for_user(request.user).get(id=updated.id)
        return Response(AssessmentAttemptCandidateSerializer(updated).data)
