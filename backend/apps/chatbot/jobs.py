"""Tenant-scoped chatbot follow-up messaging runner."""

from __future__ import annotations

from apps.chatbot.models import ChatbotSession
from apps.core.messaging import dispatch_message


def send_chatbot_followup(
    *,
    company_id: str,
    session_id: str,
    channel: str,
    recipient: str,
    message: str,
) -> dict:
    session = ChatbotSession.objects.select_related("company").get(id=session_id)
    if str(session.company_id) != str(company_id):
        raise PermissionError("Cross-tenant chatbot job rejected.")

    log = dispatch_message(
        company=session.company,
        channel=channel,
        recipient=recipient,
        subject="Application Assistant Update",
        body=message,
        template_code="chatbot_followup",
    )
    return {"dispatch_log_id": str(log.id), "status": log.status}
