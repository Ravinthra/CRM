"""M6 Round 2 Coding, Debugging, Real-Time & Practical Project Assessment models."""

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import TenantScopedMixin


class RoleTrack(models.TextChoices):
    FRONTEND = "frontend", "Frontend"
    BACKEND = "backend", "Backend"
    FULL_STACK = "full_stack", "Full Stack"
    PYTHON = "python", "Python"
    JAVA = "java", "Java"
    DATA_ANALYTICS = "data_analytics", "Data Analytics"
    AI_ML = "ai_ml", "AI/ML"
    CLOUD = "cloud", "Cloud"
    TESTING = "testing", "Testing"
    OTHER = "other", "Others"


class TaskType(models.TextChoices):
    CODING = "coding", "Coding"
    DEBUGGING = "debugging", "Debugging"
    REALTIME = "realtime", "Real-Time Problem"
    PROJECT = "project", "Small Project Task"


class CodeLanguage(models.TextChoices):
    PYTHON = "python", "Python 3"
    JAVASCRIPT = "javascript", "JavaScript (Node.js)"
    JAVA = "java", "Java"
    SQL = "sql", "SQL"


JUDGE0_LANGUAGE_IDS: dict[str, int] = {
    CodeLanguage.PYTHON: 71,
    CodeLanguage.JAVASCRIPT: 63,
    CodeLanguage.JAVA: 62,
    CodeLanguage.SQL: 82,
}


class AttemptStatus(models.TextChoices):
    INVITED = "invited", "Invited"
    IN_PROGRESS = "in_progress", "In Progress"
    SUBMITTED = "submitted", "Submitted"
    PASSED = "passed", "Passed"
    FAILED = "failed", "Failed"


class RoleAssessment(TenantScopedMixin):
    """Role-based Round 2 assessment blueprint owned strictly by one company."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="role_assessments",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_assessments",
    )
    job = models.ForeignKey(
        "jobs.Job",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="round2_assessments",
    )
    title = models.CharField(max_length=200)
    role_track = models.CharField(
        max_length=30,
        choices=RoleTrack.choices,
        default=RoleTrack.PYTHON,
        db_index=True,
    )
    instructions = models.TextField(
        default=(
            "Complete all coding, debugging, real-time, and project tasks cleanly. "
            "Tab switches and copy/paste actions are logged; copied solutions are flagged."
        )
    )
    duration_minutes = models.PositiveSmallIntegerField(default=60)
    pass_mark_percent = models.DecimalField(max_digits=5, decimal_places=2, default=60.0)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "assessments"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company", "role_track", "is_active"], name="asmt_co_tr_act_idx"),
        ]

    def clean(self) -> None:
        if (
            self.created_by_id
            and self.created_by.company_id is not None
            and self.created_by.company_id != self.company_id
        ):
            raise ValidationError("Assessment creator must belong to the same company.")
        if self.job_id and self.job.company_id != self.company_id:
            raise ValidationError("Assessment job must belong to the same company.")

    def __str__(self) -> str:
        return f"{self.title} [{self.role_track}]"


class CodingProblem(TenantScopedMixin):
    """Role-library coding, debugging, real-time, or small project task."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="coding_problems",
    )
    assessment = models.ForeignKey(
        RoleAssessment,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="problems",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_coding_problems",
    )
    role_track = models.CharField(
        max_length=30,
        choices=RoleTrack.choices,
        default=RoleTrack.PYTHON,
        db_index=True,
    )
    task_type = models.CharField(
        max_length=20,
        choices=TaskType.choices,
        default=TaskType.CODING,
        db_index=True,
    )
    title = models.CharField(max_length=200)
    prompt = models.TextField()
    language = models.CharField(
        max_length=24,
        choices=CodeLanguage.choices,
        default=CodeLanguage.PYTHON,
    )
    judge0_language_id = models.PositiveIntegerField(default=71)
    starter_code = models.TextField(blank=True)
    reference_solution = models.TextField(blank=True)
    expected_project_keywords = models.JSONField(default=list, blank=True)
    max_marks = models.PositiveSmallIntegerField(default=25)
    order_index = models.PositiveSmallIntegerField(default=1)

    class Meta:
        db_table = "coding_problems"
        ordering = ["order_index", "created_at"]
        indexes = [
            models.Index(
                fields=["company", "role_track", "task_type"],
                name="prob_co_tr_typ_idx",
            ),
        ]

    def clean(self) -> None:
        if self.assessment_id and self.assessment.company_id != self.company_id:
            raise ValidationError("Problem assessment must belong to the same company.")
        if (
            self.created_by_id
            and self.created_by.company_id is not None
            and self.created_by.company_id != self.company_id
        ):
            raise ValidationError("Problem creator must belong to the same company.")

    def save(self, *args, **kwargs) -> None:
        if self.language in JUDGE0_LANGUAGE_IDS and not kwargs.get("update_fields"):
            self.judge0_language_id = JUDGE0_LANGUAGE_IDS[self.language]
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.title} ({self.task_type})"


class ProblemTestCase(TenantScopedMixin):
    """Automated sample or hidden input/expected output case for a Round 2 problem."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="coding_test_cases",
    )
    problem = models.ForeignKey(
        CodingProblem,
        on_delete=models.CASCADE,
        related_name="test_cases",
    )
    label = models.CharField(max_length=80, default="Case 1")
    input_data = models.TextField(blank=True)
    expected_output = models.TextField()
    is_hidden = models.BooleanField(default=False)
    weight = models.PositiveSmallIntegerField(default=1)
    order_index = models.PositiveSmallIntegerField(default=1)

    class Meta:
        db_table = "test_cases"
        ordering = ["order_index", "created_at"]

    def clean(self) -> None:
        if self.problem_id and self.problem.company_id != self.company_id:
            raise ValidationError("Test case problem must belong to the same company.")


class AssessmentAttempt(TenantScopedMixin):
    """Assigned Round 2 attempt linking an Application/Candidate to a RoleAssessment."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="assessment_attempts",
    )
    application = models.ForeignKey(
        "jobs.Application",
        on_delete=models.CASCADE,
        related_name="round2_attempts",
    )
    candidate = models.ForeignKey(
        "candidates.Candidate",
        on_delete=models.CASCADE,
        related_name="round2_attempts",
    )
    job = models.ForeignKey(
        "jobs.Job",
        on_delete=models.CASCADE,
        related_name="round2_attempts",
    )
    assessment = models.ForeignKey(
        RoleAssessment,
        on_delete=models.PROTECT,
        related_name="attempts",
    )
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="invited_round2_attempts",
    )
    assigned_reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_round2_attempts",
    )
    status = models.CharField(
        max_length=24,
        choices=AttemptStatus.choices,
        default=AttemptStatus.INVITED,
        db_index=True,
    )
    instructions_accepted = models.BooleanField(default=False)
    started_at = models.DateTimeField(null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    total_score = models.DecimalField(max_digits=5, decimal_places=2, default=0.0)
    passed = models.BooleanField(default=False)

    copy_paste_count = models.PositiveIntegerField(default=0)
    tab_switch_count = models.PositiveIntegerField(default=0)
    integrity_events_json = models.JSONField(default=list, blank=True)

    plagiarism_flagged = models.BooleanField(default=False, db_index=True)
    max_plagiarism_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0.0)

    ai_evaluation_summary = models.TextField(blank=True)
    ai_evidence_json = models.JSONField(default=dict, blank=True)
    ai_model_version = models.CharField(max_length=80, blank=True)

    reviewer_notes = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_round2_attempts",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "assessment_attempts"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company", "status", "created_at"], name="att_co_st_cr_idx"),
            models.Index(fields=["company", "plagiarism_flagged"], name="att_co_plag_idx"),
        ]

    def clean(self) -> None:
        if self.application_id and self.application.company_id != self.company_id:
            raise ValidationError("Attempt application must belong to the same company.")
        if self.candidate_id and self.candidate.company_id != self.company_id:
            raise ValidationError("Attempt candidate must belong to the same company.")
        if self.job_id and self.job.company_id != self.company_id:
            raise ValidationError("Attempt job must belong to the same company.")
        if self.assessment_id and self.assessment.company_id != self.company_id:
            raise ValidationError("Attempt assessment must belong to the same company.")
        if (
            self.assigned_reviewer_id
            and self.assigned_reviewer.company_id is not None
            and self.assigned_reviewer.company_id != self.company_id
        ):
            raise ValidationError("Assigned reviewer must belong to the same company.")


class CodeSubmission(TenantScopedMixin):
    """Per-problem candidate submission (sample run or final scored submission)."""

    class SubmissionType(models.TextChoices):
        RUN_SAMPLE = "run_sample", "Sample Run"
        FINAL_SUBMIT = "final_submit", "Final Submission"

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="code_submissions",
    )
    attempt = models.ForeignKey(
        AssessmentAttempt,
        on_delete=models.CASCADE,
        related_name="submissions",
    )
    problem = models.ForeignKey(
        CodingProblem,
        on_delete=models.CASCADE,
        related_name="submissions",
    )
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="round2_submissions",
    )
    language = models.CharField(
        max_length=24,
        choices=CodeLanguage.choices,
        default=CodeLanguage.PYTHON,
    )
    source_code = models.TextField(blank=True)
    project_summary = models.TextField(blank=True)
    submission_type = models.CharField(
        max_length=20,
        choices=SubmissionType.choices,
        default=SubmissionType.FINAL_SUBMIT,
        db_index=True,
    )
    score_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0.0)
    passed_cases = models.PositiveSmallIntegerField(default=0)
    total_cases = models.PositiveSmallIntegerField(default=0)
    execution_mode = models.CharField(max_length=20, default="mock")
    sandbox_isolated = models.BooleanField(default=True)

    class Meta:
        db_table = "submissions"
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["company", "problem", "submission_type"],
                name="sub_co_pr_typ_idx",
            ),
        ]

    def clean(self) -> None:
        if self.attempt_id and self.attempt.company_id != self.company_id:
            raise ValidationError("Submission attempt must belong to the same company.")
        if self.problem_id and self.problem.company_id != self.company_id:
            raise ValidationError("Submission problem must belong to the same company.")


class ExecutionResult(TenantScopedMixin):
    """Per-test-case sandboxed Judge0 execution outcome."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="coding_execution_results",
    )
    submission = models.ForeignKey(
        CodeSubmission,
        on_delete=models.CASCADE,
        related_name="execution_results",
    )
    test_case = models.ForeignKey(
        ProblemTestCase,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="execution_results",
    )
    judge0_token = models.CharField(max_length=120, blank=True)
    status_id = models.PositiveSmallIntegerField(default=3)
    status_description = models.CharField(max_length=80, default="Accepted")
    stdout = models.TextField(blank=True)
    stderr = models.TextField(blank=True)
    compile_output = models.TextField(blank=True)
    execution_time_ms = models.PositiveIntegerField(default=0)
    memory_kb = models.PositiveIntegerField(default=0)
    passed = models.BooleanField(default=False)

    class Meta:
        db_table = "execution_results"
        ordering = ["created_at"]

    def clean(self) -> None:
        if self.submission_id and self.submission.company_id != self.company_id:
            raise ValidationError("Execution result submission must belong to the same company.")


class PlagiarismFinding(TenantScopedMixin):
    """Code similarity finding comparing submissions from distinct candidates in one company."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="plagiarism_findings",
    )
    submission = models.ForeignKey(
        CodeSubmission,
        on_delete=models.CASCADE,
        related_name="plagiarism_findings",
    )
    matched_submission = models.ForeignKey(
        CodeSubmission,
        on_delete=models.CASCADE,
        related_name="matched_in_plagiarism",
    )
    similarity_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0.0)
    flagged = models.BooleanField(default=False, db_index=True)
    summary = models.TextField(blank=True)

    class Meta:
        db_table = "plagiarism_findings"
        ordering = ["-similarity_percent", "-created_at"]

    def clean(self) -> None:
        if self.submission_id and self.submission.company_id != self.company_id:
            raise ValidationError("Plagiarism finding submission must belong to the same company.")
        if (
            self.matched_submission_id
            and self.matched_submission.company_id != self.company_id
        ):
            raise ValidationError("Cross-tenant plagiarism comparison is forbidden.")
