"""Tenant-scoped aptitude reminder & overdue attempt expiry job runners."""

from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from apps.aptitude.models import AttemptStatus, TestAttempt
from apps.core.messaging import dispatch_message
from apps.tenants.models import Company


def send_aptitude_invite_reminder(*, company_id: str, attempt_id: str) -> dict:
    attempt = TestAttempt.objects.select_related("company", "candidate", "test", "test__job").get(
        id=attempt_id
    )
    if str(attempt.company_id) != str(company_id):
        raise PermissionError("Cross-tenant aptitude reminder job rejected.")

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


def remind_expiring_aptitude_attempts(*, company_id: str | None = None) -> dict:
    """Send idempotent reminders for invited attempts expiring within 24 hours."""
    now = timezone.now()
    horizon = now + timedelta(hours=24)
    companies_qs = Company.objects.filter(is_active=True)
    if company_id:
        companies_qs = companies_qs.filter(id=company_id)

    reminded_count = 0
    companies_processed = 0
    for company in companies_qs:
        attempts = TestAttempt.objects.filter(
            company=company,
            status=AttemptStatus.INVITED,
            invite_expires_at__gt=now,
            invite_expires_at__lte=horizon,
        )
        for attempt in attempts:
            res = send_aptitude_invite_reminder(
                company_id=str(company.id), attempt_id=str(attempt.id)
            )
            if not res.get("skipped"):
                reminded_count += 1
        companies_processed += 1

    return {"companies_processed": companies_processed, "reminded_count": reminded_count}


def expire_overdue_attempts(*, company_id: str | None = None) -> dict:
    """Expire overdue INVITED aptitude attempts strictly within each company_id."""
    now = timezone.now()
    if company_id:
        updated = TestAttempt.objects.filter(
            company_id=company_id,
            status=AttemptStatus.INVITED,
            invite_expires_at__lt=now,
        ).update(status=AttemptStatus.EXPIRED, updated_at=now)
        return {"companies_processed": 1, "company_id": str(company_id), "expired_count": updated}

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
