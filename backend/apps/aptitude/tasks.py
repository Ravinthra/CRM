"""Tenant-scoped Celery background tasks for Aptitude invites & timer expiration."""

from __future__ import annotations

from celery import shared_task
from django.utils import timezone

from apps.aptitude.models import AttemptStatus, TestAttempt
from apps.core.messaging import dispatch_message


@shared_task(name="aptitude.send_invite_reminder")
def send_aptitude_invite_reminder_task(*, company_id: str, attempt_id: str) -> dict:
    attempt = TestAttempt.objects.select_related("company", "candidate", "test", "test__job").get(
        id=attempt_id
    )
    if str(attempt.company_id) != str(company_id):
        raise PermissionError("Cross-tenant Celery aptitude reminder task rejected.")

    if attempt.status != AttemptStatus.INVITED:
        return {"skipped": True, "status": attempt.status}

    log = dispatch_message(
        company=attempt.company,
        channel="email",
        recipient=attempt.candidate.email,
        subject=f"Reminder: Aptitude Test '{attempt.test.title}'",
        body=(
            f"Reminder to complete your aptitude test for '{attempt.test.job.title}' before "
            f"{attempt.invite_expires_at.isoformat()}."
        ),
        template_code="aptitude_invite_reminder",
        idempotency_key=f"aptitude-rem:{company_id}:{attempt.id}",
    )
    return {"dispatch_log_id": str(log.id), "status": log.status}


@shared_task(name="aptitude.expire_overdue_attempts")
def expire_overdue_attempts_task(*, company_id: str | None = None) -> dict:
    from apps.tenants.models import Company

    now = timezone.now()
    if company_id:
        updated = TestAttempt.objects.filter(
            company_id=company_id,
            status=AttemptStatus.INVITED,
            invite_expires_at__lt=now,
        ).update(status=AttemptStatus.EXPIRED, updated_at=now)
        return {"company_id": str(company_id), "expired_count": updated}

    companies = Company.objects.filter(is_active=True).values_list("id", flat=True)
    total_expired = 0
    processed = 0
    for cid in companies:
        total_expired += TestAttempt.objects.filter(
            company_id=cid,
            status=AttemptStatus.INVITED,
            invite_expires_at__lt=now,
        ).update(status=AttemptStatus.EXPIRED, updated_at=now)
        processed += 1
    return {"companies_processed": processed, "expired_count": total_expired}
