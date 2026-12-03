"""API views for Web Chatbot, WhatsApp Cloud API webhook, Staff Handoff & Dispatch."""

from __future__ import annotations

import hmac
import json

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import PortalType
from apps.accounts.tokens import PortalJWTAuthentication
from apps.candidates.serializers import ScreeningResultSerializer
from apps.chatbot.localization import TRANSLATIONS, get_localized_text
from apps.chatbot.models import ChatbotChannel, ChatbotMessage, ChatbotSession, ChatbotState
from apps.chatbot.serializers import (
    ChatbotSessionCreateSerializer,
    ChatbotSessionSerializer,
    ChatbotTurnRequestSerializer,
    MessageDispatchLogSerializer,
    RecruiterReplySerializer,
    WhatsAppSendSerializer,
)
from apps.chatbot.service import (
    create_chatbot_session,
    process_chatbot_turn,
    process_whatsapp_webhook,
)
from apps.core.crypto import normalize_indian_phone
from apps.core.messaging import dispatch_message
from apps.core.whatsapp_policy import has_inbound_whatsapp_conversation
from apps.jobs.models import Job
from apps.rbac.permissions import HasDynamicRBACPermission
from apps.tenants.models import Company, MessageDispatchLog, MessageTemplate
from apps.tenants.services import record_audit_event


def _resolve_optional_candidate_user(request, company: Company):
    """Optionally authenticate Bearer Candidate Portal JWT for Public/Portal Web Chatbot."""
    auth_hdr = request.META.get("HTTP_AUTHORIZATION", "")
    if not auth_hdr.startswith("Bearer "):
        return None
    try:
        auth_res = PortalJWTAuthentication().authenticate(request)
    except Exception:  # noqa: BLE001
        return None
    if not auth_res:
        return None
    user, _ = auth_res
    if user.portal_type == PortalType.CANDIDATE and user.company_id == company.id:
        return user
    return None


def _scoped_staff_chat_sessions(request):
    qs = (
        ChatbotSession.objects.filter(company_id=request.user.company_id)
        .select_related("company", "job", "candidate", "application")
        .prefetch_related("messages")
        .order_by("-updated_at")
    )
    scope = getattr(request, "rbac_scope", "own")
    if scope == "own":
        qs = qs.filter(Q(job__isnull=True) | Q(job__created_by=request.user))
    elif scope == "team" and request.user.department:
        qs = qs.filter(
            Q(job__isnull=True) | Q(job__created_by__department=request.user.department)
        )
    return qs


class PublicChatbotSessionCreateView(APIView):
    """Create a multi-language Web Chatbot session for Career Page or Candidate Portal."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        tags=["Chatbot & Messaging"],
        summary="Start Web Chatbot session in English, Tamil, or Hindi",
        request=ChatbotSessionCreateSerializer,
        responses={201: ChatbotSessionSerializer},
        auth=[],
    )
    def post(self, request, company_slug):
        company = get_object_or_404(Company, slug=company_slug, is_active=True)
        serializer = ChatbotSessionCreateSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        job_slug = serializer.validated_data.get("job_slug", "")
        job = (
            Job.objects.filter(company=company, slug=job_slug).first()
            if job_slug
            else None
        )
        cand_user = _resolve_optional_candidate_user(request, company)
        session = create_chatbot_session(
            company=company,
            channel=ChatbotChannel.WEB,
            language=serializer.validated_data["language"],
            job=job,
            user=cand_user,
        )
        refreshed = (
            ChatbotSession.objects.filter(id=session.id)
            .select_related("company", "job")
            .prefetch_related("messages")
            .get()
        )
        return Response(ChatbotSessionSerializer(refreshed).data, status=status.HTTP_201_CREATED)


class PublicChatbotSessionDetailView(APIView):
    """Retrieve a Web Chatbot session transcript strictly within company_slug."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        tags=["Chatbot & Messaging"],
        summary="Get Web Chatbot session transcript & collected state",
        responses={200: ChatbotSessionSerializer},
        auth=[],
    )
    def get(self, request, company_slug, session_id):
        company = get_object_or_404(Company, slug=company_slug, is_active=True)
        session = get_object_or_404(
            ChatbotSession.objects.select_related("company", "job").prefetch_related("messages"),
            id=session_id,
            company=company,
        )
        return Response(ChatbotSessionSerializer(session).data, status=status.HTTP_200_OK)


class PublicChatbotMessageView(APIView):
    """Send a candidate turn (text, language switch, intent, or CV file) to the Web Chatbot."""

    permission_classes = [AllowAny]
    authentication_classes = []
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    @extend_schema(
        tags=["Chatbot & Messaging"],
        summary="Send candidate message / CV upload to Web Chatbot",
        request=ChatbotTurnRequestSerializer,
        responses={200: {"type": "object"}},
        auth=[],
    )
    def post(self, request, company_slug, session_id):
        company = get_object_or_404(Company, slug=company_slug, is_active=True)
        session = get_object_or_404(
            ChatbotSession.objects.select_related("company", "job", "candidate", "application"),
            id=session_id,
            company=company,
        )
        raw_data = dict(request.data)
        if hasattr(request.data, "dict"):
            raw_data = request.data.dict()
            if "cv_file" in request.FILES:
                raw_data["cv_file"] = request.FILES["cv_file"]
        if isinstance(raw_data.get("identity_payload"), str):
            try:
                raw_data["identity_payload"] = json.loads(raw_data["identity_payload"])
            except json.JSONDecodeError:
                pass

        serializer = ChatbotTurnRequestSerializer(data=raw_data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        cand_user = _resolve_optional_candidate_user(request, company)

        try:
            turn = process_chatbot_turn(
                session=session,
                text=data.get("text", ""),
                language=data.get("language"),
                intent=data.get("intent") or None,
                cv_file=data.get("cv_file"),
                identity_payload=data.get("identity_payload"),
                actor_user=cand_user,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)

        refreshed = (
            ChatbotSession.objects.filter(id=session.id)
            .select_related("company", "job")
            .prefetch_related("messages")
            .get()
        )
        screening_data = (
            ScreeningResultSerializer(turn["screening"]).data
            if turn.get("screening") is not None
            else None
        )
        return Response(
            {
                "session": ChatbotSessionSerializer(refreshed).data,
                "reply": turn["reply"],
                "screening": screening_data,
            },
            status=status.HTTP_200_OK,
        )


class WhatsAppWebhookView(APIView):
    """WhatsApp Business Cloud API webhook with signature check & replay idempotency."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        tags=["Chatbot & Messaging"],
        summary="WhatsApp Cloud API webhook verification handshake",
        parameters=[
            OpenApiParameter(name="hub.mode", type=str, required=False),
            OpenApiParameter(name="hub.verify_token", type=str, required=False),
            OpenApiParameter(name="hub.challenge", type=str, required=False),
        ],
        responses={200: {"type": "string"}},
        auth=[],
    )
    def get(self, request, company_slug):
        get_object_or_404(Company, slug=company_slug, is_active=True)
        mode = request.query_params.get("hub.mode", "")
        token = request.query_params.get("hub.verify_token", "")
        challenge = request.query_params.get("hub.challenge", "")
        expected = (getattr(settings, "WHATSAPP_VERIFY_TOKEN", "") or "").strip()
        placeholder_markers = ("dev-only", "change-me", "replace-with-", "placeholder")
        if (
            mode == "subscribe"
            and expected
            and not any(m in expected.lower() for m in placeholder_markers)
            and hmac.compare_digest(token, expected)
        ):
            return HttpResponse(challenge, content_type="text/plain")
        return Response(
            {"detail": "Webhook verification failed."},
            status=status.HTTP_403_FORBIDDEN,
        )

    @extend_schema(
        tags=["Chatbot & Messaging"],
        summary="Receive signed WhatsApp Business Cloud API webhook event (idempotent)",
        request={"application/json": {"type": "object"}},
        responses={200: {"type": "object"}},
        auth=[],
    )
    def post(self, request, company_slug):
        company = get_object_or_404(Company, slug=company_slug, is_active=True)
        sig = request.META.get("HTTP_X_HUB_SIGNATURE_256", "")
        outcome = process_whatsapp_webhook(
            company=company,
            raw_body=request.body,
            signature_header=sig,
            payload=request.data if isinstance(request.data, dict) else {},
        )
        return Response(outcome.payload, status=outcome.status_code)


class StaffChatbotSessionListView(APIView):
    """List company chatbot & recruiter-handoff sessions (RBAC + tenant scoped)."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "candidates.read"

    @extend_schema(
        tags=["Chatbot & Messaging"],
        summary="List Web & WhatsApp chatbot sessions for staff review",
        parameters=[
            OpenApiParameter(name="handoff_only", type=bool, required=False),
            OpenApiParameter(name="channel", type=str, required=False),
            OpenApiParameter(name="language", type=str, required=False),
        ],
        responses={200: ChatbotSessionSerializer(many=True)},
    )
    def get(self, request):
        qs = _scoped_staff_chat_sessions(request)
        if request.query_params.get("handoff_only") in {"1", "true", "yes"}:
            qs = qs.filter(handoff_requested=True)
        channel = (request.query_params.get("channel") or "").strip()
        language = (request.query_params.get("language") or "").strip()
        if channel:
            qs = qs.filter(channel=channel)
        if language:
            qs = qs.filter(language=language)
        return Response(ChatbotSessionSerializer(qs[:100], many=True).data, status=200)


class StaffChatbotReplyView(APIView):
    """Send recruiter response inside a chatbot session and optionally resolve handoff."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "candidates.update"

    @extend_schema(
        tags=["Chatbot & Messaging"],
        summary="Reply to a candidate chatbot session / resolve handoff",
        request=RecruiterReplySerializer,
        responses={200: ChatbotSessionSerializer},
    )
    def post(self, request, session_id):
        session = get_object_or_404(_scoped_staff_chat_sessions(request), id=session_id)
        serializer = RecruiterReplySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reply_text = serializer.validated_data["text"].strip()
        resolve = serializer.validated_data["resolve_handoff"]

        ChatbotMessage.objects.create(
            company=session.company,
            session=session,
            sender=ChatbotMessage.Sender.RECRUITER,
            language=session.language,
            intent="recruiter_reply",
            text=reply_text,
        )
        if resolve and session.handoff_requested:
            session.handoff_resolved = True
            if session.state == ChatbotState.HANDOFF:
                session.state = ChatbotState.COMPLETED
            session.save(update_fields=["handoff_resolved", "state", "updated_at"])

        data = session.collected_data_json or {}
        if session.channel == ChatbotChannel.WHATSAPP:
            recipient = data.get("phone") or session.external_user_ref
        elif session.candidate_id:
            recipient = session.candidate.email
        elif data.get("email_encrypted"):
            from apps.core.crypto import decrypt_pii

            recipient = decrypt_pii(data["email_encrypted"])
        else:
            recipient = data.get("email")
        if recipient:
            dispatch_message(
                company=session.company,
                channel="whatsapp" if session.channel == ChatbotChannel.WHATSAPP else "email",
                recipient=recipient,
                subject=f"Recruiter Message ({session.company.name})",
                body=reply_text,
                template_code="recruiter_handoff_reply",
            )

        record_audit_event(
            company=session.company,
            actor_user=request.user,
            action="chatbot.recruiter_replied",
            module="chatbot",
            target_type="ChatbotSession",
            target_id=str(session.id),
            request=request,
        )
        refreshed = _scoped_staff_chat_sessions(request).get(id=session.id)
        return Response(ChatbotSessionSerializer(refreshed).data, status=status.HTTP_200_OK)


class StaffWhatsAppSendView(APIView):
    """Send localized WhatsApp template or custom notification via WhatsAppCloudAdapter."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "candidates.update"

    @extend_schema(
        tags=["Chatbot & Messaging"],
        summary="Dispatch outbound WhatsApp message (localized template or custom)",
        request=WhatsAppSendSerializer,
        responses={200: MessageDispatchLogSerializer},
    )
    def post(self, request):
        serializer = WhatsAppSendSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            normalized_phone = normalize_indian_phone(data["recipient_phone"])
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)

        if not has_inbound_whatsapp_conversation(
            company=request.user.company,
            recipient_phone=normalized_phone,
        ):
            record_audit_event(
                company=request.user.company,
                actor_user=request.user,
                action="messaging.whatsapp_unsolicited_blocked",
                module="chatbot",
                target_type="Company",
                target_id=str(request.user.company_id),
                reason="Outbound WhatsApp blocked until candidate initiates inbound message.",
                request=request,
            )
            return Response(
                {
                    "detail": (
                        "WhatsApp outbound messages are restricted to inbound-first replies: "
                        "the candidate must message your business WhatsApp number first."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        body = (data.get("body") or "").strip()
        tpl_code = (data.get("template_code") or "").strip()
        if not body and tpl_code:
            tpl = MessageTemplate.objects.filter(
                company=request.user.company,
                channel="whatsapp",
                code=tpl_code,
                language=data["language"],
                is_active=True,
            ).first()
            if tpl is not None:
                body = tpl.body
            elif tpl_code in TRANSLATIONS.get(data["language"], {}):
                body = get_localized_text(
                    data["language"],
                    tpl_code,
                    company_name=request.user.company.name,
                )
        if not body:
            return Response(
                {"detail": "Provide either 'body' or an active WhatsApp 'template_code'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        log = dispatch_message(
            company=request.user.company,
            channel="whatsapp",
            recipient=normalized_phone,
            body=body,
            template_code=tpl_code or "manual_whatsapp",
            metadata={"language": data["language"]},
        )
        record_audit_event(
            company=request.user.company,
            actor_user=request.user,
            action="messaging.whatsapp_dispatched",
            module="chatbot",
            target_type="MessageDispatchLog",
            target_id=str(log.id),
            request=request,
        )
        return Response(MessageDispatchLogSerializer(log).data, status=status.HTTP_200_OK)


class StaffDispatchLogListView(APIView):
    """List redacted company email/SMS/WhatsApp dispatch logs."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "candidates.read"

    @extend_schema(
        tags=["Chatbot & Messaging"],
        summary="List company redacted messaging dispatch logs",
        responses={200: MessageDispatchLogSerializer(many=True)},
    )
    def get(self, request):
        qs = MessageDispatchLog.objects.filter(company_id=request.user.company_id).order_by(
            "-created_at"
        )[:100]
        return Response(MessageDispatchLogSerializer(qs, many=True).data, status=200)
