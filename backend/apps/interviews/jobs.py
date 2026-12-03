"""Tenant-scoped interview reminder & overdue no-show sweep runners (/jobs/no-show)."""

from __future__ import annotations

import hashlib
from datetime import timedelta

from django.utils import timezone

from apps.core.messaging import dispatch_message
from apps.core.whatsapp_policy import has_inbound_whatsapp_conversation
from apps.interviews.models import Interview, InterviewStatus
from apps.tenants.models import Company


def send_interview_reminder(*, company_id: str, interview_id: str) -> dict:
    """Send idempotent email + WhatsApp reminder for an upcoming scheduled interview."""
    interview = Interview.objects.select_related("company", "candidate", "job").get(id=interview_id)
    if str(interview.company_id) != str(company_id):
        raise PermissionError("Cross-tenant interview reminder job rejected.")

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
    if phone and has_inbound_whatsapp_conversation(
        company=interview.company, recipient_phone=phone
    ):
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


def remind_upcoming_interviews(*, company_id: str | None = None) -> dict:
    """Send idempotent reminders for Round 1 interviews starting within 24 hours."""
    now = timezone.now()
    horizon = now + timedelta(hours=24)
    companies_qs = Company.objects.filter(is_active=True)
    if company_id:
        companies_qs = companies_qs.filter(id=company_id)

    reminded_count = 0
    companies_processed = 0
    for company in companies_qs:
        upcoming = Interview.objects.filter(
            company=company,
            status__in=[InterviewStatus.SCHEDULED, InterviewStatus.RESCHEDULED],
            scheduled_start_at__gt=now,
            scheduled_start_at__lte=horizon,
        )
        for iv in upcoming:
            res = send_interview_reminder(company_id=str(company.id), interview_id=str(iv.id))
            if not res.get("skipped"):
                reminded_count += 1
        companies_processed += 1

    return {"companies_processed": companies_processed, "reminded_count": reminded_count}


def check_interview_no_shows(*, company_id: str | None = None, grace_minutes: int = 15) -> dict:
    """Evaluate overdue scheduled interviews and apply Brief Section 6.3 No-show policy."""
    from apps.interviews.services import record_interview_no_show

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
        return {
            "companies_processed": 1,
            "company_id": str(company_id),
            "processed": _sweep_company(str(company_id)),
        }

    companies = Company.objects.filter(is_active=True).values_list("id", flat=True)
    total_processed = 0
    company_count = 0
    for cid in companies:
        total_processed += _sweep_company(str(cid))
        company_count += 1
    return {"companies_processed": company_count, "processed": total_processed}
