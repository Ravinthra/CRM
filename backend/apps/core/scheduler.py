"""Scheduler orchestration and idempotency execution helpers (/jobs/...)."""

from __future__ import annotations

import hmac
import time
from uuid import UUID

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.analytics.jobs import send_daily_management_summary
from apps.aptitude.jobs import expire_overdue_attempts, remind_expiring_aptitude_attempts
from apps.candidates.jobs import run_pending_screening_sweep
from apps.core.models import JobExecutionLog
from apps.interviews.jobs import check_interview_no_shows, remind_upcoming_interviews
from apps.offers.jobs import process_offer_reminders_and_expiry, send_joining_reminders
from apps.privacy.jobs import purge_expired_recordings
from apps.tenants.models import Company

SCHEDULED_JOB_PATHS: tuple[str, ...] = (
    "/jobs/screening",
    "/jobs/reminders",
    "/jobs/no-show",
    "/jobs/offer-expiry",
    "/jobs/recording-cleanup",
)

_WEAK_SECRET_MARKERS = ("placeholder", "dev-only", "change-me", "replace-with-")


def is_job_secret_configured() -> bool:
    """Return True only when CRM_JOB_SECRET is non-placeholder and >= 32 characters."""
    secret = str(getattr(settings, "CRM_JOB_SECRET", "") or "").strip()
    if len(secret) < 32:
        return False
    low = secret.lower()
    return not any(marker in low for marker in _WEAK_SECRET_MARKERS)


def verify_job_secret(provided_secret: str) -> bool:
    """Constant-time verification of X-CRM-Job-Secret; fails closed when unconfigured."""
    if not is_job_secret_configured():
        return False
    configured = str(getattr(settings, "CRM_JOB_SECRET", "") or "").strip()
    candidate = (provided_secret or "").strip()
    if not candidate:
        return False
    return hmac.compare_digest(candidate.encode("utf-8"), configured.encode("utf-8"))


def _resolve_company_id(raw_company_id: str | None) -> str | None:
    if not raw_company_id:
        return None
    parsed = UUID(str(raw_company_id))
    if not Company.objects.filter(id=parsed, is_active=True).exists():
        raise LookupError("Target active company not found.")
    return str(parsed)


def run_reminder_sweep(
    *,
    company_id: str | None = None,
    include_daily_digest: bool = False,
) -> dict:
    """Execute idempotent aptitude, interview, joining & optional daily management reminders."""
    aptitude_expired = expire_overdue_attempts(company_id=company_id)
    aptitude_rem = remind_expiring_aptitude_attempts(company_id=company_id)
    interview_rem = remind_upcoming_interviews(company_id=company_id)
    joining_rem = send_joining_reminders(company_id=company_id)

    local_now = timezone.localtime()
    digest_ran = False
    digest_res: dict = {"skipped": True, "reason": "Before 19:00 local digest window."}
    if include_daily_digest or local_now.hour >= 19:
        digest_res = send_daily_management_summary(company_id=company_id)
        digest_ran = True

    return {
        "aptitude_expired": aptitude_expired,
        "aptitude_reminders": aptitude_rem,
        "interview_reminders": interview_rem,
        "joining_reminders": joining_rem,
        "daily_digest_triggered": digest_ran,
        "daily_digest": digest_res,
    }


def execute_scheduled_job(
    *,
    job_name: str,
    idempotency_key: str = "",
    company_id: str | None = None,
    options: dict | None = None,
) -> dict:
    """Run one of the 5 brief-mandated scheduled jobs with replay-safe idempotency."""
    clean_key = (idempotency_key or "").strip()[:128]
    scoped_company_id = _resolve_company_id(company_id)
    opts = options or {}

    if clean_key:
        existing = JobExecutionLog.objects.filter(
            job_name=job_name,
            idempotency_key=clean_key,
            status=JobExecutionLog.Status.COMPLETED,
        ).first()
        if existing is not None:
            return {
                "job": job_name,
                "status": "completed",
                "idempotent_replay": True,
                "execution_id": str(existing.id),
                "company_id": str(existing.company_id) if existing.company_id else None,
                "result": existing.result_summary_json,
            }

    started = time.monotonic()
    if job_name == "screening":
        result = run_pending_screening_sweep(company_id=scoped_company_id)
    elif job_name == "reminders":
        result = run_reminder_sweep(
            company_id=scoped_company_id,
            include_daily_digest=bool(opts.get("include_daily_digest", False)),
        )
    elif job_name == "no-show":
        grace = int(opts.get("grace_minutes", 15))
        result = check_interview_no_shows(company_id=scoped_company_id, grace_minutes=grace)
    elif job_name == "offer-expiry":
        result = process_offer_reminders_and_expiry(company_id=scoped_company_id)
    elif job_name == "recording-cleanup":
        result = purge_expired_recordings(company_id=scoped_company_id)
    else:
        raise ValueError(f"Unknown scheduled job: {job_name}")

    elapsed_ms = int((time.monotonic() - started) * 1000)
    try:
        with transaction.atomic():
            log = JobExecutionLog.objects.create(
                job_name=job_name,
                idempotency_key=clean_key,
                company_id=UUID(scoped_company_id) if scoped_company_id else None,
                triggered_by=str(opts.get("triggered_by", "scheduler"))[:64],
                status=JobExecutionLog.Status.COMPLETED,
                result_summary_json=result,
                duration_ms=elapsed_ms,
            )
    except IntegrityError:
        existing = JobExecutionLog.objects.get(job_name=job_name, idempotency_key=clean_key)
        return {
            "job": job_name,
            "status": "completed",
            "idempotent_replay": True,
            "execution_id": str(existing.id),
            "company_id": str(existing.company_id) if existing.company_id else None,
            "result": existing.result_summary_json,
        }

    return {
        "job": job_name,
        "status": "completed",
        "idempotent_replay": False,
        "execution_id": str(log.id),
        "company_id": scoped_company_id,
        "duration_ms": elapsed_ms,
        "result": result,
    }
