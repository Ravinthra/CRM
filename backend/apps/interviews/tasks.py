"""Tenant-scoped Celery background tasks for Interview reminders & automated No-show checks."""

from __future__ import annotations

import hashlib

from celery import shared_task
from django.utils import timezone

from apps.core.messaging import dispatch_message
from apps.interviews.models import Interview, InterviewStatus


@shared_task(name="interviews.send_reminder")
def send_interview_reminder_task(*, company_id: str, interview_id: str) -> dict:
    """Send idempotent email + WhatsApp reminder for an upcoming scheduled interview."""
    interview = Interview.objects.select_related("company", "candidate", "job").get(id=interview_id)
    if str(interview.company_id) != str(company_id):
        raise PermissionError("Cross-tenant Celery interview reminder task rejected.")

    if interview.status not in {InterviewStatus.SCHEDULED, InterviewStatus.RESCHEDULED}:
        return {"skipped": True, "status": interview.status}

    slot_iso = (
        interview.scheduled_start_at.isoformat() if interview.scheduled_start_at else "TBD"
    )
    digest = hashlib.sha256(f"{slot_iso}:{interview.reschedule_count}".encode()).hexdigest()[:12]
    email_log = dispatch_message(
        company=interview.company,
        channel="email",
        recipient=interview.candidate.email,
        subject=f"Reminder: {interview.title}",
        body=(
            f"Reminder: Your Round 1 interview for '{interview.job.title}' is scheduled for "
            f"{slot_iso}. Join link: {interview.meeting_link}"
        ),
        template_code="interview_reminder",
        idempotency_key=f"int-rem-e:{interview.id}:{digest}",
    )
    phone = interview.candidate.get_phone_decrypted()
    if phone:
        dispatch_message(
            company=interview.company,
            channel="whatsapp",
            recipient=phone,
            subject="Interview Reminder",
            body=(
                f"Reminder: {interview.title} for {interview.job.title} at {slot_iso}. "
                f"Join: {interview.meeting_link}"
            ),
            template_code="interview_reminder",
            idempotency_key=f"int-rem-w:{interview.id}:{digest}",
        )
    return {"dispatch_log_id": str(email_log.id), "status": email_log.status}


@shared_task(name="interviews.check_no_shows")
def check_interview_no_shows_task(
    *, company_id: str | None = None, grace_minutes: int = 15
) -> dict:
    """Evaluate overdue scheduled interviews and apply Brief Section 6.3 No-show policy."""
    from datetime import timedelta

    from apps.interviews.services import record_interview_no_show
    from apps.tenants.models import Company

    cutoff = timezone.now() - timedelta(minutes=grace_minutes)

    def _sweep_company(cid: str) -> int:
        overdue = Interview.objects.select_related(
            "company", "candidate", "application", "job"
        ).filter(
            company_id=cid,
            status__in=[InterviewStatus.SCHEDULED, InterviewStatus.RESCHEDULED],
            scheduled_start_at__isnull=False,
            scheduled_start_at__lt=cutoff,
        )
        processed_count = 0
        for interview in overdue:
            record_interview_no_show(
                interview=interview,
                actor_user=None,
                reason=f"Candidate did not join within {grace_minutes} minutes of scheduled slot.",
            )
            processed_count += 1
        return processed_count

    if company_id:
        return {"company_id": str(company_id), "processed": _sweep_company(str(company_id))}

    companies = Company.objects.filter(is_active=True).values_list("id", flat=True)
    total_processed = 0
    company_count = 0
    for cid in companies:
        total_processed += _sweep_company(str(cid))
        company_count += 1
    return {"companies_processed": company_count, "processed": total_processed}
