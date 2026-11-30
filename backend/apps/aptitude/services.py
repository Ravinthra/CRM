"""M4 Aptitude test generation, proctoring strike enforcement, auto-grading & review services."""

from __future__ import annotations

import csv
import io
import secrets
from datetime import timedelta
from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import ConsentRecord, PortalType, User
from apps.aptitude.models import (
    VIOLATION_POINTS,
    AptitudeTest,
    AttemptStatus,
    IntegrityReviewStatus,
    ProctoringViolation,
    Question,
    QuestionDifficulty,
    TestAnswer,
    TestAttempt,
    ViolationType,
)
from apps.aptitude.storage import store_proctoring_bytes
from apps.core.messaging import dispatch_message
from apps.jobs.models import Application, ApplicationStatus, ApplicationStatusHistory
from apps.tenants.models import Company, Notification
from apps.tenants.services import record_audit_event


def _transition_app_status(
    *,
    application: Application,
    to_status: str,
    actor_user: User | None,
    reason: str,
) -> None:
    prev = application.status
    if prev != to_status:
        application.status = to_status
        application.save(update_fields=["status", "updated_at"])
        ApplicationStatusHistory.objects.create(
            company=application.company,
            application=application,
            from_status=prev,
            to_status=to_status,
            changed_by=actor_user,
            reason=reason[:500],
        )


@transaction.atomic
def bulk_import_questions(
    *,
    company: Company,
    created_by: User | None,
    items: list[dict[str, Any]] | None = None,
    csv_text: str = "",
) -> list[Question]:
    """Import questions from JSON array or CSV (topic,difficulty,question_text,options_pipe,correct_index,marks)."""  # noqa: E501
    parsed_items: list[dict[str, Any]] = list(items or [])
    if csv_text.strip():
        reader = csv.DictReader(io.StringIO(csv_text.strip()))
        for row in reader:
            raw_opts = row.get("options") or row.get("options_pipe") or ""
            opts = [o.strip() for o in raw_opts.split("|") if o.strip()]
            parsed_items.append(
                {
                    "topic": (row.get("topic") or "General Aptitude").strip(),
                    "difficulty": (row.get("difficulty") or "medium").strip().lower(),
                    "question_text": (row.get("question_text") or "").strip(),
                    "options_json": opts,
                    "correct_option_index": int(row.get("correct_option_index") or 0),
                    "marks": int(row.get("marks") or 1),
                    "explanation": (row.get("explanation") or "").strip(),
                }
            )

    if not parsed_items:
        raise DjangoValidationError("Provide at least one question row via items or csv_text.")

    created: list[Question] = []
    for raw in parsed_items:
        q = Question(
            company=company,
            created_by=created_by,
            topic=str(raw.get("topic") or "General Aptitude").strip()[:120],
            difficulty=str(raw.get("difficulty") or QuestionDifficulty.MEDIUM).strip().lower(),
            question_text=str(raw.get("question_text") or "").strip(),
            options_json=[str(x).strip() for x in (raw.get("options_json") or [])],
            correct_option_index=int(raw.get("correct_option_index") or 0),
            marks=max(1, int(raw.get("marks") or 1)),
            explanation=str(raw.get("explanation") or "").strip(),
        )
        q.full_clean()
        q.save()
        created.append(q)
    return created


def _build_randomized_paper(test: AptitudeTest) -> list[dict[str, Any]]:
    """Sample easy/medium/hard active questions inside company_id and randomize order cleanly."""
    rng = secrets.SystemRandom()
    company_id = test.company_id
    buckets = (
        (QuestionDifficulty.EASY, test.easy_count),
        (QuestionDifficulty.MEDIUM, test.medium_count),
        (QuestionDifficulty.HARD, test.hard_count),
    )
    chosen: list[Question] = []
    chosen_ids: set = set()
    for diff, needed in buckets:
        if needed <= 0:
            continue
        pool = list(
            Question.objects.filter(
                company_id=company_id,
                difficulty=diff,
                is_active=True,
            ).order_by("id")
        )
        if test.randomize_questions:
            rng.shuffle(pool)
        for q in pool[:needed]:
            chosen.append(q)
            chosen_ids.add(q.id)

    total_target = test.easy_count + test.medium_count + test.hard_count
    if len(chosen) < total_target:
        fallback_pool = list(
            Question.objects.filter(company_id=company_id, is_active=True)
            .exclude(id__in=chosen_ids)
            .order_by("id")
        )
        if test.randomize_questions:
            rng.shuffle(fallback_pool)
        for q in fallback_pool[: (total_target - len(chosen))]:
            chosen.append(q)

    if not chosen:
        raise DjangoValidationError(
            "Question bank has no active questions for this company. Add or import MCQs first."
        )

    if test.randomize_questions:
        rng.shuffle(chosen)

    return [
        {
            "question_id": str(q.id),
            "order": idx + 1,
            "topic": q.topic,
            "difficulty": q.difficulty,
            "question_text": q.question_text,
            "options": list(q.options_json or []),
            "marks": q.marks,
        }
        for idx, q in enumerate(chosen)
    ]


@transaction.atomic
def invite_candidate_to_aptitude(
    *,
    test: AptitudeTest,
    application: Application,
    actor_user: User | None,
    validity_hours: int | None = None,
    request=None,
) -> TestAttempt:
    """Create a unique randomized aptitude attempt invite with expiry & email notification."""
    if test.company_id != application.company_id or test.job_id != application.job_id:
        raise DjangoValidationError(
            "Aptitude test and application must belong to the same company and job."
        )
    if application.status in {
        ApplicationStatus.REJECTED,
        ApplicationStatus.WITHDRAWN,
        ApplicationStatus.NOT_QUALIFIED,
    }:
        raise DjangoValidationError(
            f"Cannot invite application in terminal/non-qualified status '{application.status}'."
        )

    paper = _build_randomized_paper(test)
    hours = validity_hours or test.invite_validity_hours or 72
    token = secrets.token_urlsafe(24)[:48]
    attempt = TestAttempt.objects.create(
        company=test.company,
        test=test,
        application=application,
        candidate=application.candidate,
        invited_by=actor_user,
        invite_token=token,
        invite_expires_at=timezone.now() + timedelta(hours=hours),
        status=AttemptStatus.INVITED,
        question_paper_json=paper,
        total_questions=len(paper),
        skipped_count=len(paper),
    )

    _transition_app_status(
        application=application,
        to_status=ApplicationStatus.APTITUDE_INVITED,
        actor_user=actor_user,
        reason=f"Invited to Aptitude Test '{test.title}' (valid {hours}h)",
    )

    dispatch_message(
        company=test.company,
        channel="email",
        recipient=application.candidate.email,
        subject=f"Aptitude Test Invitation: {test.job.title}",
        body=(
            f"You are invited to complete '{test.title}' ({test.duration_minutes} min). "
            f"Invite expires {attempt.invite_expires_at.isoformat()}."
        ),
        template_code="aptitude_invited",
        idempotency_key=f"aptitude-invite:{test.company_id}:{attempt.id}",
        metadata={
            "attempt_id": str(attempt.id),
            "test_id": str(test.id),
            "application_id": str(application.id),
        },
    )
    record_audit_event(
        company=test.company,
        actor_user=actor_user,
        action="aptitude.invited",
        module="aptitude",
        target_type="TestAttempt",
        target_id=str(attempt.id),
        reason=f"Invited candidate {application.candidate.email} to {test.title}",
        metadata={"application_id": str(application.id), "validity_hours": hours},
        request=request,
    )
    return attempt


@transaction.atomic
def start_aptitude_attempt(
    *,
    attempt: TestAttempt,
    camera_ready: bool,
    microphone_ready: bool,
    screen_share_ready: bool,
    id_photo_checked: bool,
    rules_accepted: bool,
    recording_consent_accepted: bool,
    id_photo_file=None,
    actor_user: User | None = None,
    request=None,
) -> TestAttempt:
    """Enforce camera/mic/screen-share/ID-check/DPDP consent gates strictly before starting."""
    if attempt.status in {AttemptStatus.FROZEN, AttemptStatus.TERMINATED, AttemptStatus.SUBMITTED}:
        raise DjangoValidationError(f"Attempt cannot start from status '{attempt.status}'.")
    now = timezone.now()
    if now > attempt.invite_expires_at and attempt.status == AttemptStatus.INVITED:
        attempt.status = AttemptStatus.EXPIRED
        attempt.save(update_fields=["status", "updated_at"])
        raise DjangoValidationError("Aptitude test invite link has expired.")

    missing = []
    if not camera_ready:
        missing.append("camera permission")
    if not microphone_ready:
        missing.append("microphone permission")
    if not screen_share_ready:
        missing.append("full-screen share permission")
    if not id_photo_checked:
        missing.append("ID photo verification")
    if not rules_accepted:
        missing.append("proctoring rules acceptance")
    if not recording_consent_accepted:
        missing.append("DPDP recording & proctoring consent")
    if missing:
        raise DjangoValidationError(
            "Mandatory pre-test checks incomplete: " + ", ".join(missing) + "."
        )

    id_path = attempt.id_photo_path
    if id_photo_file is not None:
        stored = store_proctoring_bytes(
            company_id=str(attempt.company_id),
            attempt_id=str(attempt.id),
            filename=getattr(id_photo_file, "name", "id_photo.png"),
            content_type=getattr(id_photo_file, "content_type", "image/png"),
            raw_bytes=id_photo_file.read(),
        )
        id_path = stored.relative_path

    if attempt.status == AttemptStatus.INVITED:
        attempt.started_at = now
        attempt.deadline_at = now + timedelta(minutes=attempt.test.duration_minutes)

    attempt.camera_ready = True
    attempt.microphone_ready = True
    attempt.screen_share_ready = True
    attempt.id_photo_checked = True
    attempt.id_photo_path = id_path
    attempt.rules_accepted = True
    attempt.recording_consent_accepted = True
    attempt.consent_recorded_at = now
    attempt.status = AttemptStatus.IN_PROGRESS
    attempt.save()

    consent_user = attempt.candidate.portal_user or actor_user
    if consent_user is not None:
        ConsentRecord.objects.create(
            company=attempt.company,
            user=consent_user,
            consent_type=ConsentRecord.ConsentType.PROCTORING,
            accepted=True,
        )
        ConsentRecord.objects.create(
            company=attempt.company,
            user=consent_user,
            consent_type=ConsentRecord.ConsentType.RECORDING,
            accepted=True,
        )

    record_audit_event(
        company=attempt.company,
        actor_user=consent_user,
        actor_email=attempt.candidate.email,
        portal_scope="candidate",
        action="aptitude.attempt_started",
        module="aptitude",
        target_type="TestAttempt",
        target_id=str(attempt.id),
        metadata={"deadline_at": attempt.deadline_at.isoformat() if attempt.deadline_at else ""},
        request=request,
    )
    return attempt


def _grade_attempt_metrics(attempt: TestAttempt) -> None:
    """Compute score metrics strictly server-side from saved TestAnswer rows."""
    paper = attempt.question_paper_json or []
    q_ids = [item["question_id"] for item in paper]
    questions = {
        str(q.id): q for q in Question.objects.filter(company=attempt.company, id__in=q_ids)
    }
    answers = {
        str(a.question_id): a
        for a in TestAnswer.objects.filter(company=attempt.company, attempt=attempt)
    }

    total_marks = 0
    earned_marks = 0
    correct = 0
    wrong = 0
    skipped = 0
    total_time = 0

    for item in paper:
        qid = item["question_id"]
        q = questions.get(qid)
        if q is None:
            continue
        total_marks += q.marks
        ans = answers.get(qid)
        if ans is None or ans.selected_option_index is None:
            skipped += 1
        else:
            total_time += ans.time_spent_seconds
            if ans.selected_option_index == q.correct_option_index:
                correct += 1
                earned_marks += q.marks
            else:
                wrong += 1

    attempt.total_questions = len(paper)
    attempt.correct_count = correct
    attempt.wrong_count = wrong
    attempt.skipped_count = skipped
    attempt.score_percentage = round((earned_marks / total_marks) * 100.0, 2) if total_marks > 0 else 0.0  # noqa: E501
    attempt.total_time_seconds = total_time
    attempt.save(
        update_fields=[
            "total_questions",
            "correct_count",
            "wrong_count",
            "skipped_count",
            "score_percentage",
            "total_time_seconds",
            "updated_at",
        ]
    )


@transaction.atomic
def save_aptitude_answer(
    *,
    attempt: TestAttempt,
    question_id: str,
    selected_option_index: int | None,
    time_spent_seconds: int = 0,
) -> TestAnswer:
    if attempt.status != AttemptStatus.IN_PROGRESS:
        raise DjangoValidationError(
            f"Cannot save answer: attempt is currently '{attempt.status}'."
        )
    if attempt.deadline_at and timezone.now() > (attempt.deadline_at + timedelta(seconds=15)):
        raise DjangoValidationError("Test timer expired; answers can no longer be edited.")

    allowed_ids = {item["question_id"] for item in (attempt.question_paper_json or [])}
    if str(question_id) not in allowed_ids:
        raise DjangoValidationError("Question does not belong to this randomized test paper.")

    q = Question.objects.get(id=question_id, company=attempt.company)
    if selected_option_index is not None and (
        selected_option_index < 0 or selected_option_index >= len(q.options_json or [])
    ):
        raise DjangoValidationError("Selected option index is out of range.")

    is_correct = (
        selected_option_index is not None and selected_option_index == q.correct_option_index
    )
    ans, _ = TestAnswer.objects.update_or_create(
        company=attempt.company,
        attempt=attempt,
        question=q,
        defaults={
            "selected_option_index": selected_option_index,
            "is_correct": is_correct,
            "time_spent_seconds": max(0, int(time_spent_seconds)),
        },
    )
    return ans


@transaction.atomic
def record_proctoring_violation(
    *,
    attempt: TestAttempt,
    violation_type: str,
    evidence_type: str = "screenshot",
    evidence_file=None,
    details: str = "",
    actor_user: User | None = None,
    request=None,
) -> dict[str, Any]:
    """Log violation + evidence clip/screenshot, deduct integrity points, enforce 3-strike rule."""
    if attempt.status != AttemptStatus.IN_PROGRESS:
        raise DjangoValidationError(
            f"Cannot log violation when attempt status is '{attempt.status}'."
        )
    if violation_type not in ViolationType.values:
        raise DjangoValidationError(f"Unsupported violation_type: {violation_type}")

    points = VIOLATION_POINTS.get(violation_type, 10)
    strike_num = attempt.violation_count + 1
    eye_only = violation_type == ViolationType.LOOKING_AWAY

    ev_path = ""
    ev_ct = ""
    ev_size = 0
    if evidence_file is not None:
        stored = store_proctoring_bytes(
            company_id=str(attempt.company_id),
            attempt_id=str(attempt.id),
            filename=getattr(evidence_file, "name", "violation.png"),
            content_type=getattr(evidence_file, "content_type", "image/png"),
            raw_bytes=evidence_file.read(),
        )
        ev_path = stored.relative_path
        ev_ct = stored.content_type
        ev_size = stored.size_bytes

    violation = ProctoringViolation.objects.create(
        company=attempt.company,
        attempt=attempt,
        violation_type=violation_type,
        strike_number=strike_num,
        points_deducted=points,
        evidence_type=(
            evidence_type if evidence_type in {"screenshot", "clip_10s"} else "screenshot"
        ),
        evidence_file_path=ev_path,
        evidence_content_type=ev_ct,
        evidence_size_bytes=ev_size,
        is_eye_gaze_only=eye_only,
        details=details[:500],
    )

    attempt.violation_count = strike_num
    attempt.integrity_score = round(max(0.0, float(attempt.integrity_score) - points), 1)
    attempt.is_flagged = True
    attempt.integrity_review_status = IntegrityReviewStatus.PENDING_REVIEW

    warning_banner = "warning_1"
    if strike_num == 1:
        warning_banner = "warning_1"
    elif strike_num == 2:
        warning_banner = "final_warning_2"
    else:
        company_settings = getattr(attempt.company, "settings", None)
        configured_action = (
            company_settings.proctoring_strike_action if company_settings else "freeze"
        )
        warning_banner = f"strike_3_{configured_action}"
        attempt.strike_action_applied = configured_action
        attempt.status = (
            AttemptStatus.TERMINATED if configured_action == "terminate" else AttemptStatus.FROZEN
        )
        attempt.submitted_at = timezone.now()
        attempt.passed = False
        attempt.save()
        _grade_attempt_metrics(attempt)
        _transition_app_status(
            application=attempt.application,
            to_status=ApplicationStatus.UNDER_INTEGRITY_REVIEW,
            actor_user=actor_user,
            reason=(
                f"3rd proctoring violation ({violation_type}); action={configured_action}; "
                "awaiting recruiter integrity review."
            ),
        )
        Notification.objects.create(
            company=attempt.company,
            recipient_user=attempt.application.job.created_by,
            portal_scope=PortalType.STAFF,
            title=f"Aptitude 3-Strike {configured_action.title()}: {attempt.candidate.full_name}",
            message=(
                f"Test '{attempt.test.title}' reached 3 violations ({violation_type}) and was "
                f"{configured_action}d for human review (Integrity {attempt.integrity_score}/100)."
            ),
        )
    if strike_num < 3:
        attempt.save(
            update_fields=[
                "violation_count",
                "integrity_score",
                "is_flagged",
                "integrity_review_status",
                "updated_at",
            ]
        )

    record_audit_event(
        company=attempt.company,
        actor_user=actor_user,
        actor_email=attempt.candidate.email,
        portal_scope="proctoring",
        action="proctoring.violation_recorded",
        module="proctoring",
        target_type="ProctoringViolation",
        target_id=str(violation.id),
        reason=f"Strike {strike_num}: {violation_type} (-{points} integrity)",
        metadata={
            "attempt_id": str(attempt.id),
            "strike_number": strike_num,
            "warning_banner": warning_banner,
            "is_eye_gaze_only": eye_only,
        },
        request=request,
    )
    return {
        "violation": violation,
        "attempt": attempt,
        "warning_banner": warning_banner,
    }


def _evaluate_pass_threshold(attempt: TestAttempt) -> bool:
    """Brief Section 6.2 strict rule: score strictly ABOVE 50% (and >= configured pass mark)."""
    required_floor = max(50.0, float(attempt.test.pass_mark_percent))
    return attempt.score_percentage > required_floor


@transaction.atomic
def submit_aptitude_attempt(
    *,
    attempt: TestAttempt,
    actor_user: User | None = None,
    request=None,
) -> TestAttempt:
    """Submit aptitude attempt, grade responses, and route flagged attempts to human review."""
    if attempt.status not in {AttemptStatus.IN_PROGRESS, AttemptStatus.FROZEN}:
        raise DjangoValidationError(f"Attempt cannot be submitted from '{attempt.status}'.")

    _grade_attempt_metrics(attempt)
    attempt.submitted_at = timezone.now()

    if attempt.violation_count > 0 or attempt.is_flagged or attempt.status == AttemptStatus.FROZEN:
        if attempt.status == AttemptStatus.IN_PROGRESS:
            attempt.status = AttemptStatus.SUBMITTED
        attempt.is_flagged = True
        attempt.integrity_review_status = IntegrityReviewStatus.PENDING_REVIEW
        attempt.passed = False
        attempt.save()
        _transition_app_status(
            application=attempt.application,
            to_status=ApplicationStatus.UNDER_INTEGRITY_REVIEW,
            actor_user=actor_user,
            reason=(
                f"Aptitude completed ({attempt.score_percentage}%) with "
                f"{attempt.violation_count} violation(s); awaiting recruiter review."
            ),
        )
        Notification.objects.create(
            company=attempt.company,
            recipient_user=attempt.application.job.created_by,
            portal_scope=PortalType.STAFF,
            title=f"Flagged Aptitude Review Needed: {attempt.candidate.full_name}",
            message=(
                f"Score {attempt.score_percentage}% | Integrity {attempt.integrity_score}/100 | "
                f"Violations: {attempt.violation_count}"
            ),
        )
    else:
        attempt.status = AttemptStatus.SUBMITTED
        attempt.integrity_review_status = IntegrityReviewStatus.NOT_REQUIRED
        attempt.passed = _evaluate_pass_threshold(attempt)
        attempt.save()
        if attempt.passed:
            _transition_app_status(
                application=attempt.application,
                to_status=ApplicationStatus.APTITUDE_PASSED,
                actor_user=actor_user,
                reason=f"Aptitude passed ({attempt.score_percentage}% > 50%, clean integrity)",
            )
            dispatch_message(
                company=attempt.company,
                channel="email",
                recipient=attempt.candidate.email,
                subject=f"Aptitude Passed: {attempt.test.job.title}",
                body=(
                    f"Congratulations! You passed '{attempt.test.title}' with "
                    f"{attempt.score_percentage}% and integrity {attempt.integrity_score}/100."
                ),
                template_code="aptitude_passed",
                idempotency_key=f"aptitude-pass:{attempt.company_id}:{attempt.id}",
            )
        else:
            _transition_app_status(
                application=attempt.application,
                to_status=ApplicationStatus.NOT_QUALIFIED,
                actor_user=actor_user,
                reason=f"Aptitude score {attempt.score_percentage}% did not exceed 50% threshold.",
            )

    record_audit_event(
        company=attempt.company,
        actor_user=actor_user,
        actor_email=attempt.candidate.email,
        portal_scope="candidate",
        action="aptitude.attempt_submitted",
        module="aptitude",
        target_type="TestAttempt",
        target_id=str(attempt.id),
        reason=f"Submitted score={attempt.score_percentage}%, integrity={attempt.integrity_score}",
        metadata={"passed": attempt.passed, "flagged": attempt.is_flagged},
        request=request,
    )
    return attempt


@transaction.atomic
def review_proctored_attempt(
    *,
    attempt: TestAttempt,
    decision: str,
    reason: str,
    actor_user: User,
    request=None,
) -> TestAttempt:
    """Recruiter/HR reviews flagged or frozen test and marks Valid or Malpractice with reason."""
    clean_reason = (reason or "").strip()
    if not clean_reason:
        raise DjangoValidationError("A written reason is mandatory for proctoring review.")
    if decision not in {"valid", "malpractice"}:
        raise DjangoValidationError("Review decision must be 'valid' or 'malpractice'.")
    if attempt.company_id != actor_user.company_id:
        raise DjangoValidationError("Cross-tenant proctoring review is forbidden.")

    _grade_attempt_metrics(attempt)
    now = timezone.now()
    attempt.reviewed_by = actor_user
    attempt.review_decision_reason = clean_reason
    attempt.reviewed_at = now

    if decision == "valid":
        attempt.integrity_review_status = IntegrityReviewStatus.CLEARED_VALID
        attempt.passed = _evaluate_pass_threshold(attempt)
        if attempt.status in {AttemptStatus.FROZEN, AttemptStatus.TERMINATED}:
            attempt.status = AttemptStatus.SUBMITTED
        attempt.save()
        if attempt.passed:
            _transition_app_status(
                application=attempt.application,
                to_status=ApplicationStatus.APTITUDE_PASSED,
                actor_user=actor_user,
                reason=f"Proctoring cleared Valid ({attempt.score_percentage}%): {clean_reason}",
            )
            dispatch_message(
                company=attempt.company,
                channel="email",
                recipient=attempt.candidate.email,
                subject=f"Aptitude Cleared & Passed: {attempt.test.job.title}",
                body=(
                    f"Your aptitude test review was marked Valid ({attempt.score_percentage}%). "
                    "You advance to Round 1."
                ),
                template_code="aptitude_passed",
                idempotency_key=f"aptitude-valid-pass:{attempt.company_id}:{attempt.id}",
            )
        else:
            _transition_app_status(
                application=attempt.application,
                to_status=ApplicationStatus.NOT_QUALIFIED,
                actor_user=actor_user,
                reason=(
                    f"Proctoring Valid, score {attempt.score_percentage}% <= 50%: {clean_reason}"
                ),
            )
    else:
        attempt.integrity_review_status = IntegrityReviewStatus.MALPRACTICE_REJECTED
        attempt.passed = False
        attempt.save()
        _transition_app_status(
            application=attempt.application,
            to_status=ApplicationStatus.REJECTED,
            actor_user=actor_user,
            reason=f"Proctoring Malpractice Confirmed: {clean_reason}",
        )
        dispatch_message(
            company=attempt.company,
            channel="email",
            recipient=attempt.candidate.email,
            subject=f"Aptitude Assessment Update: {attempt.test.job.title}",
            body=(
                "Following proctoring review, your assessment was not cleared due to integrity "
                "policy violations."
            ),
            template_code="aptitude_malpractice_rejected",
            idempotency_key=f"aptitude-malpractice:{attempt.company_id}:{attempt.id}",
        )

    record_audit_event(
        company=attempt.company,
        actor_user=actor_user,
        action="proctoring.attempt_reviewed",
        module="proctoring",
        target_type="TestAttempt",
        target_id=str(attempt.id),
        reason=clean_reason,
        metadata={
            "decision": decision,
            "score_percentage": attempt.score_percentage,
            "passed": attempt.passed,
        },
        request=request,
    )
    return attempt
