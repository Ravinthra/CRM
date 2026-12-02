"""DRF serializers for M6 Round 2 assessments (with strict Staff vs Candidate visibility)."""

from __future__ import annotations

from rest_framework import serializers

from apps.assessments.models import (
    AssessmentAttempt,
    CodeLanguage,
    CodeSubmission,
    CodingProblem,
    ExecutionResult,
    PlagiarismFinding,
    ProblemTestCase,
    RoleAssessment,
    RoleTrack,
    TaskType,
)


class ProblemTestCaseStaffSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProblemTestCase
        fields = [
            "id",
            "label",
            "input_data",
            "expected_output",
            "is_hidden",
            "weight",
            "order_index",
        ]


class ProblemTestCaseCandidateSerializer(serializers.ModelSerializer):
    """Never exposes hidden test cases to candidates."""

    class Meta:
        model = ProblemTestCase
        fields = ["id", "label", "input_data", "expected_output", "order_index"]


class ProblemTestCaseInputSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=80, required=False, default="Case 1")
    input_data = serializers.CharField(required=False, allow_blank=True, default="")
    expected_output = serializers.CharField(required=True, allow_blank=False)
    is_hidden = serializers.BooleanField(required=False, default=False)
    weight = serializers.IntegerField(min_value=1, max_value=10, required=False, default=1)


class CodingProblemCreateSerializer(serializers.Serializer):
    assessment_id = serializers.UUIDField(required=False, allow_null=True)
    role_track = serializers.ChoiceField(choices=RoleTrack.choices, default=RoleTrack.PYTHON)
    task_type = serializers.ChoiceField(choices=TaskType.choices, default=TaskType.CODING)
    title = serializers.CharField(max_length=200)
    prompt = serializers.CharField()
    language = serializers.ChoiceField(choices=CodeLanguage.choices, default=CodeLanguage.PYTHON)
    starter_code = serializers.CharField(required=False, allow_blank=True, default="")
    reference_solution = serializers.CharField(required=False, allow_blank=True, default="")
    expected_project_keywords = serializers.ListField(
        child=serializers.CharField(max_length=80),
        required=False,
        default=list,
    )
    max_marks = serializers.IntegerField(min_value=5, max_value=100, required=False, default=25)
    test_cases = ProblemTestCaseInputSerializer(many=True, required=False, default=list)


class CodingProblemStaffSerializer(serializers.ModelSerializer):
    role_track_label = serializers.CharField(source="get_role_track_display", read_only=True)
    task_type_label = serializers.CharField(source="get_task_type_display", read_only=True)
    test_cases = ProblemTestCaseStaffSerializer(many=True, read_only=True)

    class Meta:
        model = CodingProblem
        fields = [
            "id",
            "assessment_id",
            "role_track",
            "role_track_label",
            "task_type",
            "task_type_label",
            "title",
            "prompt",
            "language",
            "judge0_language_id",
            "starter_code",
            "reference_solution",
            "expected_project_keywords",
            "max_marks",
            "order_index",
            "test_cases",
            "created_at",
        ]


class CodingProblemCandidateSerializer(serializers.ModelSerializer):
    """Strips reference solutions and hidden test cases from candidate workspace payloads."""

    role_track_label = serializers.CharField(source="get_role_track_display", read_only=True)
    task_type_label = serializers.CharField(source="get_task_type_display", read_only=True)
    sample_test_cases = serializers.SerializerMethodField()

    class Meta:
        model = CodingProblem
        fields = [
            "id",
            "role_track",
            "role_track_label",
            "task_type",
            "task_type_label",
            "title",
            "prompt",
            "language",
            "judge0_language_id",
            "starter_code",
            "max_marks",
            "order_index",
            "sample_test_cases",
        ]

    def get_sample_test_cases(self, obj: CodingProblem) -> list[dict]:
        visible = [tc for tc in obj.test_cases.all() if not tc.is_hidden]
        return ProblemTestCaseCandidateSerializer(visible, many=True).data


class RoleAssessmentCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    role_track = serializers.ChoiceField(choices=RoleTrack.choices, default=RoleTrack.PYTHON)
    job_id = serializers.UUIDField(required=False, allow_null=True)
    instructions = serializers.CharField(required=False, allow_blank=True, default="")
    duration_minutes = serializers.IntegerField(min_value=15, max_value=240, default=60)
    pass_mark_percent = serializers.FloatField(min_value=1.0, max_value=100.0, default=60.0)
    problem_ids = serializers.ListField(
        child=serializers.UUIDField(),
        required=False,
        default=list,
    )


class RoleAssessmentSerializer(serializers.ModelSerializer):
    role_track_label = serializers.CharField(source="get_role_track_display", read_only=True)
    job_title = serializers.SerializerMethodField()
    problem_count = serializers.SerializerMethodField()
    problems = CodingProblemStaffSerializer(many=True, read_only=True)

    class Meta:
        model = RoleAssessment
        fields = [
            "id",
            "title",
            "role_track",
            "role_track_label",
            "job_id",
            "job_title",
            "instructions",
            "duration_minutes",
            "pass_mark_percent",
            "is_active",
            "problem_count",
            "problems",
            "created_at",
        ]

    def get_job_title(self, obj: RoleAssessment) -> str:
        return obj.job.title if obj.job_id else ""

    def get_problem_count(self, obj: RoleAssessment) -> int:
        from apps.assessments.services import _round2_problems_for_assessment

        return len(_round2_problems_for_assessment(obj))


class AssessmentAssignSerializer(serializers.Serializer):
    application_id = serializers.UUIDField()
    assessment_id = serializers.UUIDField()
    assigned_reviewer_id = serializers.UUIDField(required=False, allow_null=True)


class ExecutionResultSerializer(serializers.ModelSerializer):
    case_label = serializers.SerializerMethodField()
    is_hidden = serializers.SerializerMethodField()

    class Meta:
        model = ExecutionResult
        fields = [
            "id",
            "test_case_id",
            "case_label",
            "is_hidden",
            "judge0_token",
            "status_id",
            "status_description",
            "stdout",
            "stderr",
            "compile_output",
            "execution_time_ms",
            "memory_kb",
            "passed",
        ]

    def get_case_label(self, obj: ExecutionResult) -> str:
        return obj.test_case.label if obj.test_case_id else "Execution"

    def get_is_hidden(self, obj: ExecutionResult) -> bool:
        return bool(obj.test_case.is_hidden) if obj.test_case_id else False


class PlagiarismFindingSerializer(serializers.ModelSerializer):
    matched_candidate_name = serializers.SerializerMethodField()
    matched_candidate_email = serializers.SerializerMethodField()

    class Meta:
        model = PlagiarismFinding
        fields = [
            "id",
            "submission_id",
            "matched_submission_id",
            "matched_candidate_name",
            "matched_candidate_email",
            "similarity_percent",
            "flagged",
            "summary",
            "created_at",
        ]

    def get_matched_candidate_name(self, obj: PlagiarismFinding) -> str:
        return obj.matched_submission.attempt.candidate.full_name

    def get_matched_candidate_email(self, obj: PlagiarismFinding) -> str:
        return obj.matched_submission.attempt.candidate.email


class CodeSubmissionStaffSerializer(serializers.ModelSerializer):
    problem_title = serializers.CharField(source="problem.title", read_only=True)
    task_type = serializers.CharField(source="problem.task_type", read_only=True)
    execution_results = ExecutionResultSerializer(many=True, read_only=True)
    plagiarism_findings = PlagiarismFindingSerializer(many=True, read_only=True)

    class Meta:
        model = CodeSubmission
        fields = [
            "id",
            "problem_id",
            "problem_title",
            "task_type",
            "language",
            "source_code",
            "project_summary",
            "submission_type",
            "score_percent",
            "passed_cases",
            "total_cases",
            "execution_mode",
            "sandbox_isolated",
            "execution_results",
            "plagiarism_findings",
            "created_at",
        ]


class CodeSubmissionCandidateSerializer(serializers.ModelSerializer):
    """Exposes sample execution outcomes without disclosing hidden cases or peer code."""

    problem_title = serializers.CharField(source="problem.title", read_only=True)
    execution_results = serializers.SerializerMethodField()

    class Meta:
        model = CodeSubmission
        fields = [
            "id",
            "problem_id",
            "problem_title",
            "language",
            "source_code",
            "project_summary",
            "submission_type",
            "score_percent",
            "passed_cases",
            "total_cases",
            "execution_mode",
            "sandbox_isolated",
            "execution_results",
            "created_at",
        ]

    def get_execution_results(self, obj: CodeSubmission) -> list[dict]:
        visible = [
            er
            for er in obj.execution_results.all()
            if er.test_case_id is None or not er.test_case.is_hidden
        ]
        return ExecutionResultSerializer(visible, many=True).data


class AssessmentAttemptStaffSerializer(serializers.ModelSerializer):
    assessment_title = serializers.CharField(source="assessment.title", read_only=True)
    role_track = serializers.CharField(source="assessment.role_track", read_only=True)
    role_track_label = serializers.CharField(
        source="assessment.get_role_track_display",
        read_only=True,
    )
    pass_mark_percent = serializers.DecimalField(
        source="assessment.pass_mark_percent",
        max_digits=5,
        decimal_places=2,
        read_only=True,
    )
    job_title = serializers.CharField(source="job.title", read_only=True)
    candidate_name = serializers.CharField(source="candidate.full_name", read_only=True)
    candidate_email = serializers.CharField(source="candidate.email", read_only=True)
    assigned_reviewer_name = serializers.SerializerMethodField()
    problems = serializers.SerializerMethodField()
    submissions = CodeSubmissionStaffSerializer(many=True, read_only=True)

    class Meta:
        model = AssessmentAttempt
        fields = [
            "id",
            "application_id",
            "candidate_id",
            "candidate_name",
            "candidate_email",
            "job_id",
            "job_title",
            "assessment_id",
            "assessment_title",
            "role_track",
            "role_track_label",
            "pass_mark_percent",
            "assigned_reviewer_id",
            "assigned_reviewer_name",
            "status",
            "instructions_accepted",
            "started_at",
            "submitted_at",
            "expires_at",
            "total_score",
            "passed",
            "copy_paste_count",
            "tab_switch_count",
            "integrity_events_json",
            "plagiarism_flagged",
            "max_plagiarism_percent",
            "ai_evaluation_summary",
            "ai_evidence_json",
            "ai_model_version",
            "reviewer_notes",
            "reviewed_by_id",
            "reviewed_at",
            "problems",
            "submissions",
            "created_at",
        ]

    def get_assigned_reviewer_name(self, obj: AssessmentAttempt) -> str:
        return obj.assigned_reviewer.full_name if obj.assigned_reviewer_id else ""

    def get_problems(self, obj: AssessmentAttempt) -> list[dict]:
        from apps.assessments.services import _round2_problems_for_assessment

        return CodingProblemStaffSerializer(_round2_problems_for_assessment(obj.assessment), many=True).data  # noqa: E501


class AssessmentAttemptCandidateSerializer(serializers.ModelSerializer):
    assessment_title = serializers.CharField(source="assessment.title", read_only=True)
    role_track = serializers.CharField(source="assessment.role_track", read_only=True)
    role_track_label = serializers.CharField(
        source="assessment.get_role_track_display",
        read_only=True,
    )
    instructions = serializers.CharField(source="assessment.instructions", read_only=True)
    duration_minutes = serializers.IntegerField(
        source="assessment.duration_minutes",
        read_only=True,
    )
    pass_mark_percent = serializers.DecimalField(
        source="assessment.pass_mark_percent",
        max_digits=5,
        decimal_places=2,
        read_only=True,
    )
    job_title = serializers.CharField(source="job.title", read_only=True)
    problems = serializers.SerializerMethodField()
    submissions = CodeSubmissionCandidateSerializer(many=True, read_only=True)

    class Meta:
        model = AssessmentAttempt
        fields = [
            "id",
            "application_id",
            "job_title",
            "assessment_id",
            "assessment_title",
            "role_track",
            "role_track_label",
            "instructions",
            "duration_minutes",
            "pass_mark_percent",
            "status",
            "instructions_accepted",
            "started_at",
            "submitted_at",
            "expires_at",
            "total_score",
            "passed",
            "copy_paste_count",
            "tab_switch_count",
            "ai_evaluation_summary",
            "ai_evidence_json",
            "problems",
            "submissions",
            "created_at",
        ]

    def get_problems(self, obj: AssessmentAttempt) -> list[dict]:
        from apps.assessments.services import _round2_problems_for_assessment

        return CodingProblemCandidateSerializer(
            _round2_problems_for_assessment(obj.assessment),
            many=True,
        ).data


class CandidateStartAttemptSerializer(serializers.Serializer):
    instructions_accepted = serializers.BooleanField(default=True)


class CandidateRunSampleSerializer(serializers.Serializer):
    problem_id = serializers.UUIDField()
    language = serializers.ChoiceField(choices=CodeLanguage.choices, required=False)
    source_code = serializers.CharField(allow_blank=True)


class CandidateIntegrityEventSerializer(serializers.Serializer):
    event_type = serializers.ChoiceField(
        choices=[("copy_paste", "Copy/Paste"), ("tab_switch", "Tab Switch"), ("window_blur", "Window Blur")]  # noqa: E501
    )
    problem_id = serializers.CharField(required=False, allow_blank=True, default="")
    details = serializers.CharField(required=False, allow_blank=True, default="", max_length=240)


class CandidateSolutionItemSerializer(serializers.Serializer):
    problem_id = serializers.UUIDField()
    language = serializers.ChoiceField(choices=CodeLanguage.choices, required=False)
    source_code = serializers.CharField(required=False, allow_blank=True, default="")
    project_summary = serializers.CharField(required=False, allow_blank=True, default="")


class CandidateSubmitAssessmentSerializer(serializers.Serializer):
    solutions = CandidateSolutionItemSerializer(many=True)


class StaffAttemptReviewUpdateSerializer(serializers.Serializer):
    reviewer_notes = serializers.CharField()
    clear_plagiarism_flag = serializers.BooleanField(required=False, default=False)
