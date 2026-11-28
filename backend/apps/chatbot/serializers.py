"""Serializers for Web/WhatsApp Chatbot, Handoff Inbox, and WhatsApp Messaging."""

from __future__ import annotations

from rest_framework import serializers

from apps.chatbot.models import ChatbotLanguage, ChatbotMessage, ChatbotSession
from apps.tenants.models import MessageDispatchLog


class ChatbotMessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChatbotMessage
        fields = [
            "id",
            "sender",
            "language",
            "intent",
            "text",
            "created_at",
        ]


class ChatbotSessionSerializer(serializers.ModelSerializer):
    company_slug = serializers.CharField(source="company.slug", read_only=True)
    company_name = serializers.CharField(source="company.name", read_only=True)
    job_slug = serializers.SerializerMethodField()
    job_title = serializers.SerializerMethodField()
    messages = ChatbotMessageSerializer(many=True, read_only=True)

    class Meta:
        model = ChatbotSession
        fields = [
            "id",
            "company_slug",
            "company_name",
            "job_id",
            "job_slug",
            "job_title",
            "candidate_id",
            "application_id",
            "channel",
            "language",
            "identity_verified",
            "state",
            "collected_data_json",
            "preferred_slot_note",
            "handoff_requested",
            "handoff_reason",
            "handoff_resolved",
            "messages",
            "created_at",
            "updated_at",
        ]

    def get_job_slug(self, obj: ChatbotSession) -> str:
        return obj.job.slug if obj.job_id else ""

    def get_job_title(self, obj: ChatbotSession) -> str:
        return obj.job.title if obj.job_id else ""


class ChatbotSessionCreateSerializer(serializers.Serializer):
    job_slug = serializers.SlugField(required=False, allow_blank=True, default="")
    language = serializers.ChoiceField(
        choices=ChatbotLanguage.choices,
        default=ChatbotLanguage.ENGLISH,
    )


class ChatbotIdentityPayloadSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=160)
    email = serializers.EmailField()
    phone = serializers.CharField(max_length=32)
    consent_accepted = serializers.BooleanField()


class ChatbotTurnRequestSerializer(serializers.Serializer):
    text = serializers.CharField(required=False, allow_blank=True, default="")
    language = serializers.ChoiceField(choices=ChatbotLanguage.choices, required=False)
    intent = serializers.CharField(max_length=40, required=False, allow_blank=True, default="")
    cv_file = serializers.FileField(required=False, allow_null=True)
    identity_payload = ChatbotIdentityPayloadSerializer(required=False)


class RecruiterReplySerializer(serializers.Serializer):
    text = serializers.CharField(max_length=2000)
    resolve_handoff = serializers.BooleanField(default=True)


class WhatsAppSendSerializer(serializers.Serializer):
    recipient_phone = serializers.CharField(max_length=32)
    language = serializers.ChoiceField(
        choices=ChatbotLanguage.choices,
        default=ChatbotLanguage.ENGLISH,
    )
    template_code = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")  # noqa: E501
    body = serializers.CharField(max_length=2000, required=False, allow_blank=True, default="")


class MessageDispatchLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = MessageDispatchLog
        fields = [
            "id",
            "channel",
            "recipient_masked",
            "template_code",
            "mode",
            "status",
            "error_message",
            "created_at",
        ]
