"""Tenant-scoped CV parsing and AI screening job runners (/jobs/screening)."""

from __future__ import annotations

from apps.candidates.screening_service import run_application_screening, screen_job_applications
from apps.jobs.models import Application, ApplicationStatus, Job
from apps.tenants.models import Company
from apps.tenants.services import record_audit_event


def screen_application(*, company_id: str, application_id: str) -> dict:
    app = Application.objects.select_related("company", "job", "candidate").get(id=application_id)
    if str(app.company_id) != str(company_id):
        raise PermissionError("Cross-tenant screening execution denied.")
    res = run_application_screening(application=app)
    return {
        "screening_id": str(res.id),
        "match_score": res.match_score,
        "recommended_outcome": res.recommended_outcome,
    }


def screen_job_batch(*, company_id: str, job_id: str) -> dict:
    job = Job.objects.select_related("company").get(id=job_id)
    if str(job.company_id) != str(company_id):
        raise PermissionError("Cross-tenant batch screening denied.")
    results = screen_job_applications(job=job)
    return {"job_id": str(job.id), "screened_count": len(results)}


def run_pending_screening_sweep(*, company_id: str | None = None) -> dict:
    """Screen unscreened applications across active companies (idempotent per application)."""
    companies_qs = Company.objects.filter(is_active=True)
    if company_id:
        companies_qs = companies_qs.filter(id=company_id)

    companies_processed = 0
    screened_count = 0
    for company in companies_qs:
        pending_apps = (
            Application.objects.select_related("company", "job", "candidate")
            .filter(
                company=company,
                status=ApplicationStatus.APPLIED,
                screening_result__isnull=True,
            )
            .order_by("created_at")
        )
        company_screened = 0
        for app in pending_apps:
            run_application_screening(application=app)
            company_screened += 1
        if company_screened:
            record_audit_event(
                company=company,
                action="job.screening.executed",
                module="candidates",
                target_type="Company",
                target_id=str(company.id),
                metadata={"screened_count": company_screened},
            )
        screened_count += company_screened
        companies_processed += 1

    return {
        "companies_processed": companies_processed,
        "screened_count": screened_count,
    }
