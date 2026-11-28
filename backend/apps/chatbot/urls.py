"""URL routes for Website Chatbot, WhatsApp Webhook & Staff Handoff Inbox."""

from django.urls import path

from apps.chatbot.views import (
    PublicChatbotMessageView,
    PublicChatbotSessionCreateView,
    PublicChatbotSessionDetailView,
    StaffChatbotReplyView,
    StaffChatbotSessionListView,
    StaffDispatchLogListView,
    StaffWhatsAppSendView,
    WhatsAppWebhookView,
)

urlpatterns = [
    path(
        "chatbot/<slug:company_slug>/sessions/",
        PublicChatbotSessionCreateView.as_view(),
        name="public-chatbot-create",
    ),
    path(
        "chatbot/<slug:company_slug>/sessions/<uuid:session_id>/",
        PublicChatbotSessionDetailView.as_view(),
        name="public-chatbot-detail",
    ),
    path(
        "chatbot/<slug:company_slug>/sessions/<uuid:session_id>/messages/",
        PublicChatbotMessageView.as_view(),
        name="public-chatbot-message",
    ),
    path(
        "webhooks/whatsapp/<slug:company_slug>/",
        WhatsAppWebhookView.as_view(),
        name="whatsapp-webhook",
    ),
    path(
        "chatbot/sessions/",
        StaffChatbotSessionListView.as_view(),
        name="staff-chatbot-sessions",
    ),
    path(
        "chatbot/sessions/<uuid:session_id>/reply/",
        StaffChatbotReplyView.as_view(),
        name="staff-chatbot-reply",
    ),
    path(
        "messaging/whatsapp/send/",
        StaffWhatsAppSendView.as_view(),
        name="staff-whatsapp-send",
    ),
    path(
        "messaging/dispatch-logs/",
        StaffDispatchLogListView.as_view(),
        name="staff-dispatch-logs",
    ),
]
