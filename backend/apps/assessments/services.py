"""M6 Round 2 business services: assessment library, invites, sandboxed run, plagiarism, AI report."""  # noqa: E501

from __future__ import annotations

import hashlib
from datetime import timedelta
from decimal import Decimal
from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import User
from apps.ai_gateway.service import get_ai_gateway
from apps.assessments.judge0 import execute_problem_in_sandbox
from apps.assessments.models import (
    AssessmentAttempt,
    AttemptStatus,
    CodeLanguage,
    CodeSubmission,
    CodingProblem,
    ExecutionResult,
    ProblemTestCase,
    RoleAssessment,
    TaskType,
)
from apps.assessments.plagiarism import detect_code_plagiarism
from apps.core.messaging import dispatch_message
from apps.jobs.models import Application, ApplicationStatus
from apps.jobs.services import transition_application_status
from apps.tenants.models import Company, Notification
from apps.tenants.services import record_audit_event

VALID_INTEGRITY_EVENTS = {"copy_paste", "tab_switch", "window_blur"}


def _round2_problems_for_assessment(assessment: RoleAssessment) -> list[CodingProblem]:
    """Return assessment-bound problems or company role-track library fallback."""
    direct = list(
        CodingProblem.objects.filter(company=assessment.company, assessment=assessment)
        .prefetch_related("test_cases")
        .order_by("order_index", "created_at")
    )
    if direct:
        return direct
    return list(
        CodingProblem.objects.filter(
            company=assessment.company,
            role_track=assessment.role_track,
            assessment__isnull=True,
        )
        .prefetch_related("test_cases")
        .order_by("order_index", "created_at")
    )


@transaction.atomic
def create_coding_problem_with_cases(
    *,
    company: Company,
    actor_user: User,
    title: str,
    prompt: str,
    role_track: str,
    task_type: str = TaskType.CODING,
    language: str = CodeLanguage.PYTHON,
    starter_code: str = "",
    reference_solution: str = "",
    expected_project_keywords: list[str] | None = None,
    max_marks: int = 25,
    assessment: RoleAssessment | None = None,
    test_cases_data: list[dict[str, Any]] | None = None,
    request=None,
) -> CodingProblem:
    """Create a Round 2 problem and associated sample/hidden test cases inside one tenant."""
    if assessment is not None and assessment.company_id != company.id:
        raise DjangoValidationError("Target assessment does not belong to this company.")

    problem = CodingProblem(
        company=company,
        assessment=assessment,
        created_by=actor_user,
        role_track=role_track,
        task_type=task_type,
        title=title.strip(),
        prompt=prompt.strip(),
        language=language,
        starter_code=starter_code,
        reference_solution=reference_solution,
        expected_project_keywords=list(expected_project_keywords or []),
        max_marks=max(5, int(max_marks)),
    )
    problem.full_clean()
    problem.save()

    for idx, tc in enumerate(test_cases_data or [], start=1):
        case_obj = ProblemTestCase(
            company=company,
            problem=problem,
            label=str(tc.get("label") or f"Case {idx}")[:80],
            input_data=str(tc.get("input_data", "")),
            expected_output=str(tc.get("expected_output", "")),
            is_hidden=bool(tc.get("is_hidden", False)),
            weight=max(1, int(tc.get("weight", 1) or 1)),
            order_index=idx,
        )
        case_obj.full_clean()
        case_obj.save()

    record_audit_event(
        company=company,
        actor_user=actor_user,
        action="assessment.problem_created",
        module="assessments",
        target_type="CodingProblem",
        target_id=str(problem.id),
        request=request,
    )
    return problem


@transaction.atomic
def create_role_assessment(
    *,
    company: Company,
    actor_user: User,
    title: str,
    role_track: str,
    instructions: str = "",
    duration_minutes: int = 60,
    pass_mark_percent: float = 60.0,
    job=None,
    problem_ids: list[str] | None = None,
    request=None,
) -> RoleAssessment:
    """Create a role-specific Round 2 blueprint and link library problems if given."""
    if job is not None and job.company_id != company.id:
        raise DjangoValidationError("Job does not belong to this company.")

    assessment = RoleAssessment(
        company=company,
        created_by=actor_user,
        job=job,
        title=title.strip(),
        role_track=role_track,
        instructions=(
            instructions.strip()
            or "Solve coding, debugging, real-time, and practical project tasks carefully. "
            "Tab switches and copy/paste are monitored; copied solutions are flagged."
        ),
        duration_minutes=max(15, min(240, int(duration_minutes))),
        pass_mark_percent=Decimal(str(pass_mark_percent)),
    )
    assessment.full_clean()
    assessment.save()

    if problem_ids:
        chosen = CodingProblem.objects.filter(
            company=company,
            id__in=problem_ids,
        ).prefetch_related("test_cases")
        for order_idx, src in enumerate(chosen, start=1):
            if src.assessment_id is None:
                src.assessment = assessment
                src.order_index = order_idx
                src.save(update_fields=["assessment", "order_index", "updated_at"])
            elif src.assessment_id != assessment.id:
                clone = CodingProblem.objects.create(
                    company=company,
                    assessment=assessment,
                    created_by=actor_user,
                    role_track=src.role_track,
                    task_type=src.task_type,
                    title=src.title,
                    prompt=src.prompt,
                    language=src.language,
                    judge0_language_id=src.judge0_language_id,
                    starter_code=src.starter_code,
                    reference_solution=src.reference_solution,
                    expected_project_keywords=src.expected_project_keywords,
                    max_marks=src.max_marks,
                    order_index=order_idx,
                )
                for tc in src.test_cases.all():
                    ProblemTestCase.objects.create(
                        company=company,
                        problem=clone,
                        label=tc.label,
                        input_data=tc.input_data,
                        expected_output=tc.expected_output,
                        is_hidden=tc.is_hidden,
                        weight=tc.weight,
                        order_index=tc.order_index,
                    )

    record_audit_event(
        company=company,
        actor_user=actor_user,
        action="assessment.blueprint_created",
        module="assessments",
        target_type="RoleAssessment",
        target_id=str(assessment.id),
        request=request,
    )
    return assessment


@transaction.atomic
def assign_round2_assessment(
    *,
    company: Company,
    actor_user: User,
    application: Application,
    assessment: RoleAssessment,
    assigned_reviewer: User | None = None,
    request=None,
) -> AssessmentAttempt:
    """Invite/assign a candidate application to a Round 2 role assessment."""
    if application.company_id != company.id or assessment.company_id != company.id:
        raise DjangoValidationError("Cross-company Round 2 assignment is forbidden.")
    if application.status in {
        ApplicationStatus.REJECTED,
        ApplicationStatus.WITHDRAWN,
        ApplicationStatus.NOT_QUALIFIED,
    }:
        raise DjangoValidationError(
            f"Cannot assign Round 2 assessment for application in '{application.status}' status."
        )
    if assigned_reviewer is not None and assigned_reviewer.company_id != company.id:
        raise DjangoValidationError("Assigned reviewer must belong to the same company.")

    problems = _round2_problems_for_assessment(assessment)
    if not problems:
        raise DjangoValidationError(
            f"No Round 2 problems exist for '{assessment.title}' ({assessment.role_track})."
        )

    attempt = AssessmentAttempt(
        company=company,
        application=application,
        candidate=application.candidate,
        job=application.job,
        assessment=assessment,
        invited_by=actor_user,
        assigned_reviewer=assigned_reviewer,
        status=AttemptStatus.INVITED,
    )
    attempt.full_clean()
    attempt.save()

    digest = hashlib.sha256(f"{attempt.id}:{assessment.id}".encode()).hexdigest()[:12]
    dispatch_message(
        company=company,
        channel="email",
        recipient=application.candidate.email,
        subject=f"Round 2 Coding & Practical Assessment: {assessment.title}",
        body=(
            f"Hi {application.candidate.full_name}, you have been invited to Round 2 "
            f"({assessment.get_role_track_display()}) for '{application.job.title}'. "
            f"Pass mark: {assessment.pass_mark_percent}%. Open the Candidate Portal to begin."
        ),
        template_code="round2_assessment_invite",
        idempotency_key=f"r2-inv-e:{attempt.id}:{digest}",
        metadata={"attempt_id": str(attempt.id), "application_id": str(application.id)},
    )
    if application.candidate.portal_user_id:
        Notification.objects.create(
            company=company,
            recipient_user=application.candidate.portal_user,
            portal_scope="candidate",
            title=f"Round 2 Invite: {assessment.title}",
            message=f"Your coding & practical test for '{application.job.title}' is ready.",
            channel=Notification.Channel.IN_APP,
        )
    if assigned_reviewer is not None:
        Notification.objects.create(
            company=company,
            recipient_user=assigned_reviewer,
            portal_scope="staff",
            title=f"Assigned Round 2 Review: {application.job.title}",
            message=f"Assigned candidate {application.candidate.full_name} for Round 2.",
            channel=Notification.Channel.IN_APP,
        )

    record_audit_event(
        company=company,
        actor_user=actor_user,
        action="assessment.attempt_invited",
        module="assessments",
        target_type="AssessmentAttempt",
        target_id=str(attempt.id),
        request=request,
    )
    return attempt


@transaction.atomic
def start_round2_attempt(
    *,
    attempt: AssessmentAttempt,
    actor_user: User,
    instructions_accepted: bool,
    request=None,
) -> AssessmentAttempt:
    """Record instruction acknowledgment and activate timed Round 2 workspace."""
    if not instructions_accepted:
        raise DjangoValidationError("You must accept the Round 2 instructions before starting.")

    locked = AssessmentAttempt.objects.select_for_update().get(pk=attempt.pk)
    now = timezone.now()
    if locked.status == AttemptStatus.INVITED:
        locked.status = AttemptStatus.IN_PROGRESS
        locked.instructions_accepted = True
        locked.started_at = now
        locked.expires_at = now + timedelta(minutes=locked.assessment.duration_minutes)
        locked.save(
            update_fields=[
                "status",
                "instructions_accepted",
                "started_at",
                "expires_at",
                "updated_at",
            ]
        )
        record_audit_event(
            company=locked.company,
            actor_user=actor_user,
            action="assessment.attempt_started",
            module="assessments",
            target_type="AssessmentAttempt",
            target_id=str(locked.id),
            request=request,
        )
    return locked


@transaction.atomic
def record_round2_integrity_event(
    *,
    attempt: AssessmentAttempt,
    event_type: str,
    details: str = "",
    problem_id: str = "",
) -> AssessmentAttempt:
    """Persist candidate editor integrity telemetry (copy/paste, tab/window switch)."""
    if event_type not in VALID_INTEGRITY_EVENTS:
        raise DjangoValidationError("Invalid Round 2 integrity event type.")

    locked = AssessmentAttempt.objects.select_for_update().get(pk=attempt.pk)
    events = list(locked.integrity_events_json or [])
    events.append(
        {
            "event_type": event_type,
            "problem_id": problem_id,
            "details": (details or "")[:240],
            "timestamp": timezone.now().isoformat(),
        }
    )
    locked.integrity_events_json = events[-100:]
    if event_type == "copy_paste":
        locked.copy_paste_count += 1
    else:
        locked.tab_switch_count += 1
    locked.save(
        update_fields=[
            "integrity_events_json",
            "copy_paste_count",
            "tab_switch_count",
            "updated_at",
        ]
    )
    return locked


def _score_cases_against_outcomes(test_cases: list[ProblemTestCase], outcomes: list) -> tuple[float, int, int]:  # noqa: E501
    if not test_cases:
        return 0.0, 0, 0
    total_weight = sum(max(1, tc.weight) for tc in test_cases)
    earned_weight = 0
    passed_count = 0
    for tc, out in zip(test_cases, outcomes, strict=True):
        if out.passed:
            passed_count += 1
            earned_weight += max(1, tc.weight)
    pct = round((earned_weight / total_weight) * 100.0, 2) if total_weight > 0 else 0.0
    return pct, passed_count, len(test_cases)


@transaction.atomic
def run_round2_sample_tests(
    *,
    attempt: AssessmentAttempt,
    problem: CodingProblem,
    actor_user: User,
    source_code: str,
    language: str,
) -> CodeSubmission:
    """Execute visible sample test cases inside isolated Judge0 sandbox (never Django host)."""
    if problem.company_id != attempt.company_id:
        raise DjangoValidationError("Problem does not belong to attempt company.")
    if attempt.status == AttemptStatus.INVITED:
        raise DjangoValidationError("Accept assessment instructions before running code.")

    sample_cases = list(problem.test_cases.filter(is_hidden=False).order_by("order_index"))
    if not sample_cases:
        sample_cases = list(problem.test_cases.all().order_by("order_index")[:1])

    outcomes = execute_problem_in_sandbox(
        source_code=source_code,
        language=language,
        judge0_language_id=problem.judge0_language_id,
        starter_code=problem.starter_code,
        task_type=problem.task_type,
        test_cases=sample_cases,
    )
    score_pct, passed_cases, total_cases = _score_cases_against_outcomes(sample_cases, outcomes)
    exec_mode = outcomes[0].execution_mode if outcomes else "mock"

    submission = CodeSubmission.objects.create(
        company=attempt.company,
        attempt=attempt,
        problem=problem,
        submitted_by=actor_user,
        language=language,
        source_code=source_code,
        submission_type=CodeSubmission.SubmissionType.RUN_SAMPLE,
        score_percent=Decimal(str(score_pct)),
        passed_cases=passed_cases,
        total_cases=total_cases,
        execution_mode=exec_mode,
        sandbox_isolated=True,
    )
    for tc, out in zip(sample_cases, outcomes, strict=True):
        ExecutionResult.objects.create(
            company=attempt.company,
            submission=submission,
            test_case=tc,
            judge0_token=out.judge0_token,
            status_id=out.status_id,
            status_description=out.status_description,
            stdout=out.stdout,
            stderr=out.stderr,
            compile_output=out.compile_output,
            execution_time_ms=out.execution_time_ms,
            memory_kb=out.memory_kb,
            passed=out.passed,
        )
    return submission


@transaction.atomic
def submit_round2_assessment(
    *,
    attempt: AssessmentAttempt,
    actor_user: User,
    solutions: list[dict[str, Any]],
    request=None,
) -> AssessmentAttempt:
    """Submit Round 2 solutions -> isolated Judge0 scoring -> plagiarism check -> AI report."""
    locked = AssessmentAttempt.objects.select_for_update().get(pk=attempt.pk)
    if locked.status in {AttemptStatus.PASSED, AttemptStatus.FAILED}:
        raise DjangoValidationError("Round 2 assessment has already been finalized.")
    if locked.status == AttemptStatus.INVITED:
        locked.instructions_accepted = True
        locked.started_at = timezone.now()

    problems = _round2_problems_for_assessment(locked.assessment)
    sol_map = {str(s["problem_id"]): s for s in solutions}

    eval_items: list[dict[str, Any]] = []
    final_submissions: list[CodeSubmission] = []
    any_plag_flagged = False
    max_plag_pct = 0.0

    for prob in problems:
        payload = sol_map.get(str(prob.id), {})
        code = str(payload.get("source_code", "") or prob.starter_code or "")
        proj_summary = str(payload.get("project_summary", "") or "")
        lang = str(payload.get("language") or prob.language)

        all_cases = list(prob.test_cases.all().order_by("order_index"))
        if prob.task_type == TaskType.PROJECT:
            sub = CodeSubmission.objects.create(
                company=locked.company,
                attempt=locked,
                problem=prob,
                submitted_by=actor_user,
                language=lang,
                source_code=code,
                project_summary=proj_summary,
                submission_type=CodeSubmission.SubmissionType.FINAL_SUBMIT,
                score_percent=Decimal("0.00"),
                passed_cases=0,
                total_cases=0,
                execution_mode="ai_rubric",
                sandbox_isolated=True,
            )
            score_pct, passed_cases, total_cases = 0.0, 0, 0
        else:
            outcomes = execute_problem_in_sandbox(
                source_code=code,
                language=lang,
                judge0_language_id=prob.judge0_language_id,
                starter_code=prob.starter_code,
                task_type=prob.task_type,
                test_cases=all_cases,
            )
            score_pct, passed_cases, total_cases = _score_cases_against_outcomes(
                all_cases, outcomes
            )
            exec_mode = outcomes[0].execution_mode if outcomes else "mock"
            sub = CodeSubmission.objects.create(
                company=locked.company,
                attempt=locked,
                problem=prob,
                submitted_by=actor_user,
                language=lang,
                source_code=code,
                project_summary=proj_summary,
                submission_type=CodeSubmission.SubmissionType.FINAL_SUBMIT,
                score_percent=Decimal(str(score_pct)),
                passed_cases=passed_cases,
                total_cases=total_cases,
                execution_mode=exec_mode,
                sandbox_isolated=True,
            )
            for tc, out in zip(all_cases, outcomes, strict=True):
                ExecutionResult.objects.create(
                    company=locked.company,
                    submission=sub,
                    test_case=tc,
                    judge0_token=out.judge0_token,
                    status_id=out.status_id,
                    status_description=out.status_description,
                    stdout=out.stdout,
                    stderr=out.stderr,
                    compile_output=out.compile_output,
                    execution_time_ms=out.execution_time_ms,
                    memory_kb=out.memory_kb,
                    passed=out.passed,
                )

            findings = detect_code_plagiarism(submission=sub)
            for f in findings:
                sim_val = float(f.similarity_percent)
                max_plag_pct = max(max_plag_pct, sim_val)
                if f.flagged:
                    any_plag_flagged = True

        final_submissions.append(sub)
        eval_items.append(
            {
                "problem_id": str(prob.id),
                "title": prob.title,
                "task_type": prob.task_type,
                "max_marks": prob.max_marks,
                "score_percent": score_pct,
                "passed_cases": passed_cases,
                "total_cases": total_cases,
                "source_code": code,
                "project_summary": proj_summary,
                "expected_project_keywords": prob.expected_project_keywords,
            }
        )

    ai_out = get_ai_gateway().evaluate_round2_assessment(
        company=locked.company,
        attempt_id=str(locked.id),
        role_track=locked.assessment.role_track,
        job_title=locked.job.title,
        pass_mark_percent=float(locked.assessment.pass_mark_percent),
        problem_results=eval_items,
        copy_paste_count=locked.copy_paste_count,
        tab_switch_count=locked.tab_switch_count,
        plagiarism_flagged=any_plag_flagged,
        max_plagiarism_percent=max_plag_pct,
    )

    for sub in final_submissions:
        if sub.problem.task_type == TaskType.PROJECT:
            ps = ai_out.project_scores_by_problem_id.get(str(sub.problem_id), 0.0)
            sub.score_percent = Decimal(str(ps))
            sub.save(update_fields=["score_percent", "updated_at"])

    locked.submitted_at = timezone.now()
    locked.total_score = Decimal(str(ai_out.total_score))
    locked.passed = ai_out.passed
    locked.status = AttemptStatus.PASSED if ai_out.passed else AttemptStatus.FAILED
    locked.plagiarism_flagged = any_plag_flagged
    locked.max_plagiarism_percent = Decimal(str(round(max_plag_pct, 2)))
    locked.ai_evaluation_summary = ai_out.summary_reason
    locked.ai_evidence_json = ai_out.evidence
    locked.ai_model_version = ai_out.model_version
    locked.save()

    if locked.passed and locked.application.status not in {
        ApplicationStatus.ROUND_2_PASSED,
        ApplicationStatus.CLIENT_APPROVED,
        ApplicationStatus.HR_INTERVIEW,
        ApplicationStatus.SELECTED,
        ApplicationStatus.OFFER_SENT,
        ApplicationStatus.OFFER_ACCEPTED,
        ApplicationStatus.JOINED,
    }:
        transition_application_status(
            application=locked.application,
            to_status=ApplicationStatus.ROUND_2_PASSED,
            actor=actor_user,
            reason=f"Passed Round 2 ({locked.assessment.role_track}) with {ai_out.total_score}%.",
            request=request,
        )

    digest = hashlib.sha256(f"{locked.id}:{locked.total_score}".encode()).hexdigest()[:12]
    dispatch_message(
        company=locked.company,
        channel="email",
        recipient=locked.candidate.email,
        subject=f"Round 2 Result: {locked.assessment.title}",
        body=(
            f"Your Round 2 coding & practical assessment score is {ai_out.total_score}% "
            f"({'Passed >= 60%' if locked.passed else 'Did not meet pass mark'})."
        ),
        template_code="round2_assessment_result",
        idempotency_key=f"r2-res-e:{locked.id}:{digest}",
        metadata={"attempt_id": str(locked.id), "passed": locked.passed},
    )

    staff_recipient = locked.assigned_reviewer or locked.invited_by
    if staff_recipient is not None:
        Notification.objects.create(
            company=locked.company,
            recipient_user=staff_recipient,
            portal_scope="staff",
            title=f"Round 2 Completed ({ai_out.total_score}%): {locked.candidate.full_name}",
            message=(
                f"{'PASSED' if locked.passed else 'FAILED'} · "
                f"{'PLAGIARISM FLAGGED' if any_plag_flagged else 'Clean integrity'}"
            ),
            channel=Notification.Channel.IN_APP,
        )

    record_audit_event(
        company=locked.company,
        actor_user=actor_user,
        action="assessment.attempt_submitted",
        module="assessments",
        target_type="AssessmentAttempt",
        target_id=str(locked.id),
        reason=ai_out.summary_reason,
        request=request,
    )
    return locked


@transaction.atomic
def save_round2_reviewer_notes(
    *,
    attempt: AssessmentAttempt,
    actor_user: User,
    reviewer_notes: str,
    clear_plagiarism_flag: bool = False,
    request=None,
) -> AssessmentAttempt:
    """Save human reviewer commentary/verification on Round 2 results."""
    notes = (reviewer_notes or "").strip()
    if not notes:
        raise DjangoValidationError("Reviewer feedback notes are mandatory.")

    locked = AssessmentAttempt.objects.select_for_update().get(pk=attempt.pk)
    locked.reviewer_notes = notes
    locked.reviewed_by = actor_user
    locked.reviewed_at = timezone.now()
    if clear_plagiarism_flag and locked.plagiarism_flagged:
        locked.plagiarism_flagged = False
    locked.save(
        update_fields=[
            "reviewer_notes",
            "reviewed_by",
            "reviewed_at",
            "plagiarism_flagged",
            "updated_at",
        ]
    )
    record_audit_event(
        company=locked.company,
        actor_user=actor_user,
        action="assessment.attempt_reviewed",
        module="assessments",
        target_type="AssessmentAttempt",
        target_id=str(locked.id),
        reason=notes,
        request=request,
    )
    return locked


def candidate_assessments_queryset_for_user(user: User):
    return (
        AssessmentAttempt.objects.filter(company_id=user.company_id)
        .filter(Q(candidate__portal_user=user) | Q(candidate__email__iexact=user.email))
        .select_related("assessment", "job", "candidate", "application")
        .prefetch_related("submissions__execution_results", "submissions__plagiarism_findings")
        .order_by("-created_at")
    )
