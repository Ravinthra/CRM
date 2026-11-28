"""Tenant-scoped Celery background tasks for Jobs & Applications (Phase 2)."""

from __future__ import annotations

from celery import shared_task

from apps.core.messaging import dispatch_message
from apps.jobs.models import Application, Job


@shared_task(name="jobs.notify_job_published", bind=True)
def notify_job_published_task(self, *, company_id: str, job_id: str) -> dict[str, str]:
    """Send tenant-scoped notifications when a job is approved and published."""
    job = Job.objects.select_related("company", "created_by").get(id=job_id)
    if str(job.company_id) != str(company_id):
        raise PermissionError("Cross-tenant job publish notification blocked.")

    dispatch_message(
        company=job.company,
        channel="email",
        recipient=job.created_by.email,
        subject=f"Job Published: {job.title}",
        body=f"Job '{job.title}' is now Open and active on career/feed channels.",
        template_code="job_published",
        idempotency_key=f"job-published:{job.company_id}:{job.id}",
    )
    return {"company_id": str(company_id), "job_id": str(job.id)}


@shared_task(name="jobs.notify_application_received", bind=True)
def notify_application_received_task(
    self,
    *,
    company_id: str,
    application_id: str,
) -> dict[str, str]:
    """Send confirmation message on application receipt (strictly tenant-scoped)."""
    app = Application.objects.select_related("company", "job", "candidate").get(id=application_id)
    if str(app.company_id) != str(company_id):
        raise PermissionError("Cross-tenant application notification blocked.")

    dispatch_message(
        company=app.company,
        channel="email",
        recipient=app.candidate.email,
        subject=f"Application received for {app.job.title}",
        body=(
            f"Thank you {app.candidate.full_name}. Your application for {app.job.title} at "
            f"{app.company.name} has been received."
        ),
        template_code="application_received",
        idempotency_key=f"app-received:{app.company_id}:{app.id}",
    )
    return {"company_id": str(company_id), "application_id": str(app.id)}
