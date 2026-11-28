"""Tenant-scoped background Celery tasks for Phase 1 (exports & notifications)."""

from __future__ import annotations

from celery import shared_task
from django.utils import timezone

from apps.core.messaging import dispatch_message
from apps.tenants.models import AuditLog, Notification, TenantExportArtifact
from apps.tenants.services import build_audit_csv_bytes, get_tenant_storage_root


@shared_task(name="tenants.export_audit_logs", bind=True)
def export_audit_logs_task(
    self,
    *,
    company_id: str,
    requested_by_user_id: str,
    export_id: str,
) -> dict[str, str | int]:
    """Generate a tenant-scoped CSV audit export inside <company_id>/exports/."""
    artifact = TenantExportArtifact.objects.select_related("company", "requested_by").get(
        id=export_id
    )
    if str(artifact.company_id) != str(company_id):
        artifact.status = TenantExportArtifact.Status.FAILED
        artifact.error_message = "Tenant mismatch inside background export task."
        artifact.save(update_fields=["status", "error_message"])
        raise PermissionError("Cross-tenant export execution blocked.")

    if (
        artifact.requested_by.company_id is not None
        and str(artifact.requested_by.company_id) != str(company_id)
    ):
        artifact.status = TenantExportArtifact.Status.FAILED
        artifact.error_message = "Cross-tenant requester blocked."
        artifact.save(update_fields=["status", "error_message"])
        raise PermissionError("Requester does not belong to target company.")

    qs = AuditLog.objects.filter(company_id=company_id).order_by("-created_at")
    csv_bytes = build_audit_csv_bytes(qs)

    tenant_root = get_tenant_storage_root(company_id)
    export_dir = tenant_root / "exports"
    export_dir.mkdir(parents=True, exist_ok=True)
    rel_path = f"{company_id}/exports/audit_{export_id}.csv"
    file_path = export_dir / f"audit_{export_id}.csv"
    file_path.write_bytes(csv_bytes)

    artifact.file_rel_path = rel_path
    artifact.row_count = qs.count()
    artifact.status = TenantExportArtifact.Status.COMPLETED
    artifact.completed_at = timezone.now()
    artifact.save(update_fields=["file_rel_path", "row_count", "status", "completed_at"])

    return {
        "export_id": str(artifact.id),
        "company_id": str(company_id),
        "row_count": artifact.row_count,
        "file_rel_path": rel_path,
    }


@shared_task(name="tenants.send_notification", bind=True)
def send_notification_task(self, *, company_id: str, notification_id: str) -> dict[str, str]:
    """Idempotent tenant-scoped notification dispatch."""
    notif = Notification.objects.select_related("company", "recipient_user").get(
        id=notification_id
    )
    if str(notif.company_id) != str(company_id):
        raise PermissionError("Cross-tenant notification dispatch blocked.")

    if notif.channel != Notification.Channel.IN_APP and notif.recipient_user_id:
        dispatch_message(
            company=notif.company,
            channel=notif.channel,
            recipient=notif.recipient_user.email,
            subject=notif.title,
            body=notif.message,
            idempotency_key=f"notif:{notif.company_id}:{notif.id}",
        )
    return {"notification_id": str(notif.id), "company_id": str(company_id)}
