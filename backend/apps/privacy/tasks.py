"""Tenant-scoped Celery retention purge tasks (default 90 days, editable)."""

from __future__ import annotations

from celery import shared_task

from apps.privacy.services import purge_expired_company_media
from apps.tenants.models import Company


@shared_task(name="privacy.purge_expired_recordings")
def purge_expired_recordings_task(*, company_id: str | None = None) -> dict:
    """Purge aged interview recordings and proctoring evidence per company retention settings."""
    qs = Company.objects.filter(is_active=True).select_related("settings")
    if company_id:
        qs = qs.filter(id=company_id)

    total_recs = 0
    total_clips = 0
    total_photos = 0
    runs = 0
    for company in qs:
        log = purge_expired_company_media(company=company)
        total_recs += log.recordings_purged
        total_clips += log.proctoring_clips_purged
        total_photos += log.id_photos_purged
        runs += 1

    return {
        "companies_processed": runs,
        "recordings_purged": total_recs,
        "proctoring_clips_purged": total_clips,
        "id_photos_purged": total_photos,
    }
