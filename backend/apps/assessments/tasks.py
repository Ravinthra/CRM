"""Tenant-scoped Celery background tasks for M6 Round 2 invites and plagiarism checks."""

from __future__ import annotations

import hashlib

from celery import shared_task

from apps.assessments.models import AssessmentAttempt, CodeSubmission
from apps.assessments.plagiarism import detect_code_plagiarism
from apps.core.messaging import dispatch_message


@shared_task(name="assessments.send_round2_invite")
def send_round2_invite_task(*, company_id: str, attempt_id: str) -> dict:
    """Idempotently dispatch Round 2 invite notification within strict tenant boundary."""
    attempt = AssessmentAttempt.objects.select_related(
        "company",
        "candidate",
        "job",
        "assessment",
    ).get(id=attempt_id)
    if str(attempt.company_id) != str(company_id):
        raise PermissionError("Cross-tenant Celery Round 2 invite task rejected.")

    digest = hashlib.sha256(f"{attempt.id}:{attempt.assessment_id}".encode()).hexdigest()[:12]
    log = dispatch_message(
        company=attempt.company,
        channel="email",
        recipient=attempt.candidate.email,
        subject=f"Round 2 Reminder: {attempt.assessment.title}",
        body=(
            f"Reminder to complete your Round 2 assessment for '{attempt.job.title}' "
            f"({attempt.assessment.get_role_track_display()})."
        ),
        template_code="round2_assessment_invite",
        idempotency_key=f"r2-rem-e:{attempt.id}:{digest}",
        metadata={"attempt_id": str(attempt.id)},
    )
    return {"dispatch_log_id": str(log.id), "status": log.status}


@shared_task(name="assessments.process_plagiarism_audit")
def process_plagiarism_audit_task(*, company_id: str, attempt_id: str) -> dict:
    """Run/verify intra-company code plagiarism detection for finalized attempt submissions."""
    attempt = AssessmentAttempt.objects.select_related("company").get(id=attempt_id)
    if str(attempt.company_id) != str(company_id):
        raise PermissionError("Cross-tenant Celery plagiarism audit task rejected.")

    subs = CodeSubmission.objects.filter(
        company=attempt.company,
        attempt=attempt,
        submission_type=CodeSubmission.SubmissionType.FINAL_SUBMIT,
    ).select_related("problem")

    findings_count = 0
    flagged = False
    for sub in subs:
        existing_findings = sub.plagiarism_findings.all()
        if not existing_findings.exists():
            created = detect_code_plagiarism(submission=sub)
            findings_count += len(created)
            if any(f.flagged for f in created):
                flagged = True
        else:
            findings_count += existing_findings.count()
            if existing_findings.filter(flagged=True).exists():
                flagged = True

    return {
        "attempt_id": str(attempt.id),
        "company_id": str(company_id),
        "findings": findings_count,
        "plagiarism_flagged": flagged,
    }
