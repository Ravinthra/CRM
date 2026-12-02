"""M4 Question Bank, Aptitude Tests, Attempts, Answers, and Proctoring Violation models."""

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import TenantScopedMixin


class QuestionDifficulty(models.TextChoices):
    EASY = "easy", "Easy"
    MEDIUM = "medium", "Medium"
    HARD = "hard", "Hard"


class ViolationType(models.TextChoices):
    NO_FACE = "no_face", "No face in camera"
    MULTIPLE_FACES = "multiple_faces", "More than one face"
    LOOKING_AWAY = "looking_away", "Looking away > 5 seconds"
    TALKING_NOISE = "talking_noise", "Talking / other voices"
    TAB_SWITCH = "tab_switch", "Tab or window switch"
    FULLSCREEN_EXIT = "fullscreen_exit", "Left fullscreen"
    SCREEN_SHARE_STOPPED = "screen_share_stopped", "Screen share stopped"
    COPY_PASTE = "copy_paste", "Copy / paste detected"
    PHONE_DETECTED = "phone_detected", "Phone detected"


VIOLATION_POINTS: dict[str, int] = {
    ViolationType.NO_FACE: 15,
    ViolationType.MULTIPLE_FACES: 25,
    ViolationType.LOOKING_AWAY: 5,
    ViolationType.TALKING_NOISE: 10,
    ViolationType.TAB_SWITCH: 10,
    ViolationType.FULLSCREEN_EXIT: 10,
    ViolationType.SCREEN_SHARE_STOPPED: 20,
    ViolationType.COPY_PASTE: 15,
    ViolationType.PHONE_DETECTED: 20,
}


class AttemptStatus(models.TextChoices):
    INVITED = "invited", "Invited"
    IN_PROGRESS = "in_progress", "In progress"
    SUBMITTED = "submitted", "Submitted"
    FROZEN = "frozen", "Frozen for review"
    TERMINATED = "terminated", "Terminated on strike 3"
    EXPIRED = "expired", "Invite expired"


class IntegrityReviewStatus(models.TextChoices):
    NOT_REQUIRED = "not_required", "No flags"
    PENDING_REVIEW = "pending_review", "Pending recruiter review"
    CLEARED_VALID = "cleared_valid", "Reviewed: Valid"
    MALPRACTICE_REJECTED = "malpractice_rejected", "Reviewed: Malpractice"


class Question(TenantScopedMixin):
    """Tenant-scoped MCQ item stored in the company question bank."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="aptitude_questions",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_aptitude_questions",
    )
    topic = models.CharField(max_length=120, db_index=True)
    difficulty = models.CharField(
        max_length=20,
        choices=QuestionDifficulty.choices,
        default=QuestionDifficulty.MEDIUM,
        db_index=True,
    )
    question_text = models.TextField()
    options_json = models.JSONField(default=list)
    correct_option_index = models.PositiveSmallIntegerField(default=0)
    marks = models.PositiveSmallIntegerField(default=1)
    explanation = models.TextField(blank=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "question_bank"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company", "topic", "difficulty"], name="qbank_comp_topic_diff_idx"),  # noqa: E501
        ]

    def clean(self) -> None:
        if (
            self.created_by_id
            and self.created_by.company_id is not None
            and self.created_by.company_id != self.company_id
        ):
            raise ValidationError("Question creator must belong to the same company.")
        opts = self.options_json or []
        if not isinstance(opts, list) or len(opts) < 2:
            raise ValidationError("Question must define at least 2 answer options.")
        if any(not str(o).strip() for o in opts):
            raise ValidationError("Question options cannot be blank.")
        if self.correct_option_index >= len(opts):
            raise ValidationError("correct_option_index must point to an existing option.")

    def __str__(self) -> str:
        return f"[{self.difficulty}] {self.topic}: {self.question_text[:60]}"


class AptitudeTest(TenantScopedMixin):
    """Aptitude assessment configuration bound to a company Job."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="aptitude_tests",
    )
    job = models.ForeignKey(
        "jobs.Job",
        on_delete=models.CASCADE,
        related_name="aptitude_tests",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_aptitude_tests",
    )
    title = models.CharField(max_length=200)
    instructions = models.TextField(
        blank=True,
        default=(
            "Camera, microphone, full-screen share, ID photo verification, and DPDP consent "
            "are mandatory before starting. Switching tabs, extra faces, or stopping screen share "
            "triggers automated proctoring strikes."
        ),
    )
    duration_minutes = models.PositiveSmallIntegerField(default=30)
    pass_mark_percent = models.FloatField(default=50.0)
    easy_count = models.PositiveSmallIntegerField(default=2)
    medium_count = models.PositiveSmallIntegerField(default=2)
    hard_count = models.PositiveSmallIntegerField(default=1)
    randomize_questions = models.BooleanField(default=True)
    invite_validity_hours = models.PositiveSmallIntegerField(default=72)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "aptitude_tests"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company", "job", "is_active"], name="apttest_comp_job_act_idx"),
        ]

    def clean(self) -> None:
        if self.job_id and self.job.company_id != self.company_id:
            raise ValidationError("AptitudeTest job must belong to the same company.")
        if self.created_by_id and self.created_by.company_id != self.company_id:
            raise ValidationError("AptitudeTest creator must belong to the same company.")
        if (self.easy_count + self.medium_count + self.hard_count) < 1:
            raise ValidationError("AptitudeTest must include at least 1 question.")
        if self.duration_minutes < 1:
            raise ValidationError("duration_minutes must be at least 1 minute.")

    def __str__(self) -> str:
        return f"{self.title} ({self.duration_minutes} min)"


class TestAttempt(TenantScopedMixin):
    """Individual candidate aptitude test attempt with proctoring gates, score, and review."""

    __test__ = False

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="aptitude_attempts",
    )
    test = models.ForeignKey(
        AptitudeTest,
        on_delete=models.CASCADE,
        related_name="attempts",
    )
    application = models.ForeignKey(
        "jobs.Application",
        on_delete=models.CASCADE,
        related_name="aptitude_attempts",
    )
    candidate = models.ForeignKey(
        "candidates.Candidate",
        on_delete=models.CASCADE,
        related_name="aptitude_attempts",
    )
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sent_aptitude_invites",
    )
    invite_token = models.CharField(max_length=64, unique=True, db_index=True)
    invite_expires_at = models.DateTimeField()
    status = models.CharField(
        max_length=20,
        choices=AttemptStatus.choices,
        default=AttemptStatus.INVITED,
        db_index=True,
    )
    question_paper_json = models.JSONField(default=list)

    # Pre-test readiness & DPDP consent checks
    camera_ready = models.BooleanField(default=False)
    microphone_ready = models.BooleanField(default=False)
    screen_share_ready = models.BooleanField(default=False)
    id_photo_checked = models.BooleanField(default=False)
    id_photo_path = models.CharField(max_length=500, blank=True)
    rules_accepted = models.BooleanField(default=False)
    recording_consent_accepted = models.BooleanField(default=False)
    consent_recorded_at = models.DateTimeField(null=True, blank=True)

    started_at = models.DateTimeField(null=True, blank=True)
    deadline_at = models.DateTimeField(null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)

    # Auto-grading metrics
    total_questions = models.PositiveSmallIntegerField(default=0)
    correct_count = models.PositiveSmallIntegerField(default=0)
    wrong_count = models.PositiveSmallIntegerField(default=0)
    skipped_count = models.PositiveSmallIntegerField(default=0)
    score_percentage = models.FloatField(default=0.0)
    total_time_seconds = models.PositiveIntegerField(default=0)

    # Proctoring & integrity review
    violation_count = models.PositiveSmallIntegerField(default=0)
    integrity_score = models.FloatField(default=100.0)
    is_flagged = models.BooleanField(default=False, db_index=True)
    strike_action_applied = models.CharField(max_length=20, blank=True)
    integrity_review_status = models.CharField(
        max_length=30,
        choices=IntegrityReviewStatus.choices,
        default=IntegrityReviewStatus.NOT_REQUIRED,
        db_index=True,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_aptitude_attempts",
    )
    review_decision_reason = models.TextField(blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    passed = models.BooleanField(default=False, db_index=True)

    class Meta:
        db_table = "test_attempts"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["company", "status", "is_flagged"], name="attempt_comp_stat_flag_idx"),  # noqa: E501
            models.Index(fields=["company", "candidate"], name="attempt_comp_cand_idx"),
        ]

    def clean(self) -> None:
        if self.test_id and self.test.company_id != self.company_id:
            raise ValidationError("TestAttempt test must belong to the same company.")
        if self.application_id and self.application.company_id != self.company_id:
            raise ValidationError("TestAttempt application must belong to the same company.")
        if self.candidate_id and self.candidate.company_id != self.company_id:
            raise ValidationError("TestAttempt candidate must belong to the same company.")

    def __str__(self) -> str:
        return f"Attempt {self.id} ({self.status} · {self.score_percentage}%)"


class TestAnswer(TenantScopedMixin):
    """Per-question candidate response and time tracking inside an attempt."""

    __test__ = False

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="aptitude_answers",
    )
    attempt = models.ForeignKey(
        TestAttempt,
        on_delete=models.CASCADE,
        related_name="answers",
    )
    question = models.ForeignKey(
        Question,
        on_delete=models.CASCADE,
        related_name="attempt_answers",
    )
    selected_option_index = models.SmallIntegerField(null=True, blank=True)
    is_correct = models.BooleanField(default=False)
    time_spent_seconds = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "aptitude_answers"
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["attempt", "question"],
                name="uq_aptitude_answer_attempt_q",
            ),
        ]


class ProctoringViolation(TenantScopedMixin):
    """Recorded proctoring violation with strike count, deduction, and clip/screenshot."""

    company = models.ForeignKey(
        "tenants.Company",
        on_delete=models.CASCADE,
        related_name="proctoring_violations",
    )
    attempt = models.ForeignKey(
        TestAttempt,
        on_delete=models.CASCADE,
        related_name="violations",
    )
    violation_type = models.CharField(
        max_length=40,
        choices=ViolationType.choices,
        db_index=True,
    )
    strike_number = models.PositiveSmallIntegerField(default=1)
    points_deducted = models.PositiveSmallIntegerField(default=10)
    evidence_type = models.CharField(max_length=20, default="screenshot")
    evidence_file_path = models.CharField(max_length=500, blank=True)
    evidence_content_type = models.CharField(max_length=120, blank=True)
    evidence_size_bytes = models.PositiveIntegerField(default=0)
    is_eye_gaze_only = models.BooleanField(default=False)
    details = models.TextField(blank=True)
    occurred_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "proctoring_violations"
        ordering = ["occurred_at"]
        indexes = [
            models.Index(fields=["company", "attempt", "strike_number"], name="proc_comp_att_strike_idx"),  # noqa: E501
        ]
