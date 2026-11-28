"""Tenant-scoped Celery tasks for Chatbot follow-ups and async messaging."""

from __future__ import annotations

from celery import shared_task

from apps.chatbot.models import ChatbotSession
from apps.core.messaging import dispatch_message


@shared_task(name="chatbot.send_followup_message")
def send_chatbot_followup_task(
    *,
    company_id: str,
    session_id: str,
    channel: str,
    recipient: str,
    message: str,
) -> dict:
    session = ChatbotSession.objects.select_related("company").get(id=session_id)
    if str(session.company_id) != str(company_id):
        raise PermissionError("Cross-tenant Celery chatbot task rejected.")

    log = dispatch_message(
        company=session.company,
        channel=channel,
        recipient=recipient,
        subject="Application Assistant Update",
        body=message,
        template_code="chatbot_followup",
    )
    return {"dispatch_log_id": str(log.id), "status": log.status}
