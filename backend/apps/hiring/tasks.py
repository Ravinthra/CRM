"""Tenant-scoped Celery tasks for Client Sharing and HR Interview notifications."""

from __future__ import annotations

import hashlib

from celery import shared_task

from apps.core.messaging import dispatch_message
from apps.hiring.models import HRInterview, SharedCandidateRecord
from apps.tenants.models import Company


def _bounded_key(prefix: str, raw: str) -> str:
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}:{digest}"[:120]


@shared_task(name="hiring.notify_client_share")
def notify_client_candidate_shared_task(*, company_id: str, share_id: str) -> dict:
    """Send idempotent email notification when a candidate is shared to Client Portal."""
    company = Company.objects.get(id=company_id)
    share = (
        SharedCandidateRecord.objects.select_related(
            "candidate",
            "job",
            "client",
            "shared_with_user",
        )
        .get(id=share_id)
    )
    if share.company_id != company.id:
        raise PermissionError("Cross-tenant share notification denied.")

    recipient = (
        (share.shared_with_user.email if share.shared_with_user else "")
        or (share.client.contact_email if share.client else "")
    )
    if not recipient:
        return {"status": "skipped", "reason": "No client contact email configured."}

    log = dispatch_message(
        company=company,
        channel="email",
        recipient=recipient,
        subject=f"Candidate Shared for Review: {share.candidate.full_name} — {share.job.title}",
        body=(
            f"A shortlisted candidate ({share.candidate.full_name}) has been shared for "
            f"{share.job.title} in the Client Portal. Please review scores and approve/reject."
        ),
        template_code="client_candidate_shared",
        idempotency_key=_bounded_key("hiring-share", f"{company.id}:{share.id}"),
        metadata={
            "share_id": str(share.id),
            "application_id": str(share.application_id),
            "job_id": str(share.job_id),
        },
    )
    return {"status": log.status, "dispatch_id": str(log.id)}


@shared_task(name="hiring.notify_hr_interview")
def notify_hr_interview_scheduled_task(*, company_id: str, hr_interview_id: str) -> dict:
    """Dispatch idempotent Teams/Meet link notifications for a scheduled HR interview."""
    company = Company.objects.get(id=company_id)
    hr_interview = (
        HRInterview.objects.select_related("candidate", "job", "hr_reviewer")
        .get(id=hr_interview_id)
    )
    if hr_interview.company_id != company.id:
        raise PermissionError("Cross-tenant HR interview notification denied.")

    dispatched: list[str] = []
    if hr_interview.candidate.email:
        cand_log = dispatch_message(
            company=company,
            channel="email",
            recipient=hr_interview.candidate.email,
            subject=f"HR Interview Scheduled: {hr_interview.job.title}",
            body=(
                f"Your final HR interview for {hr_interview.job.title} is scheduled at "
                f"{hr_interview.scheduled_start_at.isoformat()}. "
                f"Join link: {hr_interview.meeting_link}"
            ),
            template_code="hr_interview_scheduled",
            idempotency_key=_bounded_key("hiring-hr-cand", f"{company.id}:{hr_interview.id}"),
            metadata={"hr_interview_id": str(hr_interview.id)},
        )
        dispatched.append(str(cand_log.id))

    if hr_interview.hr_reviewer and hr_interview.hr_reviewer.email:
        hr_log = dispatch_message(
            company=company,
            channel="email",
            recipient=hr_interview.hr_reviewer.email,
            subject=(
                f"HR Review Assigned: {hr_interview.candidate.full_name} "
                f"— {hr_interview.job.title}"
            ),
            body=(
                f"HR Interview scheduled at {hr_interview.scheduled_start_at.isoformat()}. "
                f"Meeting link: {hr_interview.meeting_link}"
            ),
            template_code="hr_interview_reviewer",
            idempotency_key=_bounded_key("hiring-hr-rev", f"{company.id}:{hr_interview.id}"),
            metadata={"hr_interview_id": str(hr_interview.id)},
        )
        dispatched.append(str(hr_log.id))

    return {"dispatched_count": len(dispatched), "dispatch_ids": dispatched}
