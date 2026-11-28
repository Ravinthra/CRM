"""Tenant-scoped Celery tasks for background CV parsing and AI screening."""

from __future__ import annotations

from celery import shared_task

from apps.candidates.screening_service import run_application_screening, screen_job_applications
from apps.jobs.models import Application, Job


@shared_task(name="candidates.screen_application")
def screen_application_task(*, company_id: str, application_id: str) -> dict:
    app = Application.objects.select_related("company", "job", "candidate").get(id=application_id)
    if str(app.company_id) != str(company_id):
        raise PermissionError("Cross-tenant Celery screening execution denied.")
    res = run_application_screening(application=app)
    return {
        "screening_id": str(res.id),
        "match_score": res.match_score,
        "recommended_outcome": res.recommended_outcome,
    }


@shared_task(name="candidates.screen_job_batch")
def screen_job_batch_task(*, company_id: str, job_id: str) -> dict:
    job = Job.objects.select_related("company").get(id=job_id)
    if str(job.company_id) != str(company_id):
        raise PermissionError("Cross-tenant Celery batch screening denied.")
    results = screen_job_applications(job=job)
    return {"job_id": str(job.id), "screened_count": len(results)}
