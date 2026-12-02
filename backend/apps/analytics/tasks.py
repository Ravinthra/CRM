"""Tenant-scoped Celery task for daily management hiring analytics digest emails."""

from __future__ import annotations

import hashlib

from celery import shared_task
from django.utils import timezone

from apps.accounts.models import PortalType, User
from apps.analytics.services import compute_analytics_dashboard
from apps.core.messaging import dispatch_message
from apps.rbac.models import UserRole
from apps.tenants.models import Company, Notification
from apps.tenants.services import record_audit_event


def _digest_key(company_id: str, recipient_id: str, day_iso: str) -> str:
    raw = f"{company_id}:{recipient_id}:{day_iso}"
    return f"mgmt-digest:{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]}"


@shared_task(name="analytics.send_daily_management_summary")
def send_daily_management_summary_task(*, company_id: str | None = None) -> dict:
    """Send daily KPI summary email & notification strictly within each company_id."""
    if not company_id:
        active_ids = Company.objects.filter(is_active=True).values_list("id", flat=True)
        total_sent = 0
        processed = 0
        for cid in active_ids:
            res = send_daily_management_summary_task(company_id=str(cid))
            total_sent += int(res.get("sent_count", 0))
            processed += 1
        return {
            "companies_processed": processed,
            "sent_count": total_sent,
            "date": timezone.localdate().isoformat(),
        }

    company = Company.objects.get(id=company_id)
    dashboard = compute_analytics_dashboard(company=company, scope="all")
    kpis = dashboard["kpis"]
    offers = dashboard["offers"]
    joinings = dashboard["joinings"]
    today_iso = timezone.localdate().isoformat()

    recipient_ids = list(
        UserRole.objects.filter(
            company=company,
            role__name__in=["Management", "Admin"],
            user__is_active=True,
            user__portal_type=PortalType.STAFF,
        ).values_list("user_id", flat=True)
    )
    recipients = User.objects.filter(company=company, id__in=recipient_ids, is_active=True)

    subject = f"Daily Hiring Summary ({today_iso}) — {company.name}"
    body = (
        f"Open Jobs: {kpis['open_jobs']} | Applications Today: {kpis['applications_today']} | "
        f"Shortlist Rate: {kpis['shortlist_rate_pct']}% | Offers Sent/Accepted: "
        f"{offers['sent_total']}/{offers['accepted']} | Joined: {joinings['joined']} | "
        f"Pending Integrity Flags: {kpis['integrity_flags_pending_review']} | "
        f"Cost-per-Hire: INR {dashboard['cost_per_hire']['cost_per_hire_inr']}"
    )

    sent_count = 0
    for user in recipients:
        if user.company_id != company.id:
            raise PermissionError("Cross-tenant management digest recipient blocked.")
        dispatch_message(
            company=company,
            channel="email",
            recipient=user.email,
            subject=subject,
            body=body,
            template_code="daily_management_summary",
            idempotency_key=_digest_key(str(company.id), str(user.id), today_iso),
            metadata={"date": today_iso},
        )
        Notification.objects.create(
            company=company,
            recipient_user=user,
            portal_scope="staff",
            title=subject,
            message=body,
        )
        sent_count += 1

    record_audit_event(
        company=company,
        action="analytics.daily_summary_sent",
        module="analytics",
        target_type="Company",
        target_id=str(company.id),
        metadata={"recipient_count": sent_count, "date": today_iso},
    )
    return {"company_id": str(company.id), "sent_count": sent_count, "date": today_iso}
