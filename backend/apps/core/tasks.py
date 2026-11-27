"""Core background tasks (Celery diagnostic ping)."""

from __future__ import annotations

from celery import shared_task


@shared_task(name="core.ping", bind=True)
def ping_task(self, company_id: str | None = None) -> dict[str, str | None]:
    """Diagnostic Celery task confirming worker serialization and tenant-id convention."""
    return {
        "status": "pong",
        "task_id": str(self.request.id) if self.request.id else "eager",
        "company_id": company_id,
    }
