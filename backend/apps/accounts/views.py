"""Authentication & Portal isolation API views (Staff JWT, Client OTP, Candidate OTP)."""

from __future__ import annotations

from django.contrib.auth.models import update_last_login
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import ConsentRecord, PortalType, User
from apps.accounts.serializers import (
    AuthenticatedUserSerializer,
    AuthTokenResponseSerializer,
    ConsentRecordSerializer,
    ConsentSubmitSerializer,
    LogoutRequestSerializer,
    OTPRequestResponseSerializer,
    OTPRequestSerializer,
    OTPVerifySerializer,
    PortalSummarySerializer,
    StaffLoginRequestSerializer,
)
from apps.accounts.services import OTP_TTL_SECONDS, request_portal_otp, verify_portal_otp
from apps.accounts.tokens import issue_portal_tokens
from apps.rbac.permissions import IsCandidatePortalUser, IsClientPortalUser
from apps.tenants.models import Company
from apps.tenants.services import record_audit_event


class StaffLoginView(APIView):
    """Authenticate Staff or Platform Super Admin users with email/password -> JWT."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "auth_login"

    @extend_schema(
        tags=["Auth"],
        summary="Staff & Super Admin JWT login",
        request=StaffLoginRequestSerializer,
        responses={200: AuthTokenResponseSerializer},
        auth=[],
    )
    def post(self, request):
        serializer = StaffLoginRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"].strip().lower()
        password = serializer.validated_data["password"]
        company_slug = (serializer.validated_data.get("company_slug") or "").strip()

        candidates = User.objects.select_related("company").filter(
            email=email,
            portal_type__in=[PortalType.STAFF, PortalType.SUPER_ADMIN],
            is_active=True,
        )
        if company_slug:
            candidates = candidates.filter(company__slug=company_slug)

        users = list(candidates)
        if len(users) > 1:
            return Response(
                {"detail": "Multiple companies match this email. Provide company_slug."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = users[0] if users else None
        if user is None or not user.check_password(password):
            return Response(
                {"detail": "Invalid email, password, or company workspace."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        if user.company_id and not user.company.is_active:
            return Response(
                {"detail": "Company workspace is inactive."},
                status=status.HTTP_403_FORBIDDEN,
            )

        update_last_login(None, user)
        tokens = issue_portal_tokens(user, user.portal_type)
        record_audit_event(
            company=user.company,
            actor_user=user,
            action="auth.staff_login",
            module="auth",
            target_type="User",
            target_id=str(user.id),
            request=request,
        )
        return Response(
            {
                **tokens,
                "portal_scope": user.portal_type,
                "user": AuthenticatedUserSerializer(user).data,
            },
            status=status.HTTP_200_OK,
        )


class LogoutView(APIView):
    """Blacklist refresh token and record logout audit event."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Auth"],
        summary="Logout and blacklist refresh token",
        request=LogoutRequestSerializer,
        responses={200: {"type": "object", "properties": {"detail": {"type": "string"}}}},
    )
    def post(self, request):
        serializer = LogoutRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            token = RefreshToken(serializer.validated_data["refresh"])
            token.blacklist()
        except TokenError:
            return Response(
                {"detail": "Invalid refresh token."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        record_audit_event(
            company=request.user.company,
            actor_user=request.user,
            action="auth.logout",
            module="auth",
            target_type="User",
            target_id=str(request.user.id),
            request=request,
        )
        return Response({"detail": "Logged out successfully."}, status=status.HTTP_200_OK)


class AuthMeView(APIView):
    """Return authenticated user profile, tenant summary, and live DB permissions."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Auth"],
        summary="Get current user identity and resolved RBAC permissions",
        responses={200: AuthenticatedUserSerializer},
    )
    def get(self, request):
        return Response(AuthenticatedUserSerializer(request.user).data, status=status.HTTP_200_OK)


class ClientOTPRequestView(APIView):
    """Request single-use hashed email OTP for the isolated Client Portal."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "otp_request"

    @extend_schema(
        tags=["Client Portal Auth"],
        summary="Request Client Portal email OTP",
        request=OTPRequestSerializer,
        responses={200: OTPRequestResponseSerializer},
        auth=[],
    )
    def post(self, request):
        serializer = OTPRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        company = Company.objects.filter(
            slug=serializer.validated_data["company_slug"],
            is_active=True,
        ).first()
        if company is not None:
            request_portal_otp(
                company=company,
                email=serializer.validated_data["email"],
                portal_scope=PortalType.CLIENT,
                request=request,
            )
        return Response(
            {
                "detail": "If an active client account exists, a verification code has been sent.",
                "expires_in_seconds": OTP_TTL_SECONDS,
            },
            status=status.HTTP_200_OK,
        )


class ClientOTPVerifyView(APIView):
    """Verify Client Portal email OTP and issue portal_scope='client' JWT."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "otp_verify"

    @extend_schema(
        tags=["Client Portal Auth"],
        summary="Verify Client Portal email OTP",
        request=OTPVerifySerializer,
        responses={200: AuthTokenResponseSerializer},
        auth=[],
    )
    def post(self, request):
        serializer = OTPVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        company = Company.objects.filter(
            slug=serializer.validated_data["company_slug"],
            is_active=True,
        ).first()
        if company is None:
            return Response(
                {"detail": "Invalid company or verification code."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        user, err = verify_portal_otp(
            company=company,
            email=serializer.validated_data["email"],
            portal_scope=PortalType.CLIENT,
            otp_code=serializer.validated_data["otp"],
            request=request,
        )
        if user is None:
            return Response({"detail": err}, status=status.HTTP_401_UNAUTHORIZED)

        tokens = issue_portal_tokens(user, PortalType.CLIENT)
        return Response(
            {
                **tokens,
                "portal_scope": PortalType.CLIENT,
                "user": AuthenticatedUserSerializer(user).data,
            },
            status=status.HTTP_200_OK,
        )


class CandidateOTPRequestView(APIView):
    """Request single-use hashed email OTP for the isolated Candidate Portal."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "otp_request"

    @extend_schema(
        tags=["Candidate Portal Auth"],
        summary="Request Candidate Portal email OTP",
        request=OTPRequestSerializer,
        responses={200: OTPRequestResponseSerializer},
        auth=[],
    )
    def post(self, request):
        serializer = OTPRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        company = Company.objects.filter(
            slug=serializer.validated_data["company_slug"],
            is_active=True,
        ).first()
        if company is not None:
            request_portal_otp(
                company=company,
                email=serializer.validated_data["email"],
                portal_scope=PortalType.CANDIDATE,
                auto_provision_candidate=True,
                full_name=serializer.validated_data.get("full_name", ""),
                phone=serializer.validated_data.get("phone", ""),
                request=request,
            )
        return Response(
            {
                "detail": "If the company workspace is active, a verification code has been sent.",
                "expires_in_seconds": OTP_TTL_SECONDS,
            },
            status=status.HTTP_200_OK,
        )


class CandidateOTPVerifyView(APIView):
    """Verify Candidate Portal email OTP + DPDP consent and issue portal_scope='candidate' JWT."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "otp_verify"

    @extend_schema(
        tags=["Candidate Portal Auth"],
        summary="Verify Candidate Portal email OTP",
        request=OTPVerifySerializer,
        responses={200: AuthTokenResponseSerializer},
        auth=[],
    )
    def post(self, request):
        serializer = OTPVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        company = Company.objects.filter(
            slug=serializer.validated_data["company_slug"],
            is_active=True,
        ).first()
        if company is None:
            return Response(
                {"detail": "Invalid company or verification code."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        user, err = verify_portal_otp(
            company=company,
            email=serializer.validated_data["email"],
            portal_scope=PortalType.CANDIDATE,
            otp_code=serializer.validated_data["otp"],
            consent_accepted=serializer.validated_data.get("consent_accepted", False),
            request=request,
        )
        if user is None:
            status_code = (
                status.HTTP_400_BAD_REQUEST
                if "consent" in err.lower()
                else status.HTTP_401_UNAUTHORIZED
            )
            return Response({"detail": err}, status=status_code)

        tokens = issue_portal_tokens(user, PortalType.CANDIDATE)
        return Response(
            {
                **tokens,
                "portal_scope": PortalType.CANDIDATE,
                "user": AuthenticatedUserSerializer(user).data,
            },
            status=status.HTTP_200_OK,
        )


class ClientPortalSummaryView(APIView):
    """Client-only summary endpoint (strictly rejects staff and candidate tokens)."""

    permission_classes = [IsClientPortalUser]

    @extend_schema(
        tags=["Client Portal"],
        summary="Client Portal authenticated workspace summary",
        responses={200: PortalSummarySerializer},
    )
    def get(self, request):
        return Response(
            {
                "portal_scope": PortalType.CLIENT,
                "user": AuthenticatedUserSerializer(request.user).data,
                "company": {
                    "id": request.user.company.id,
                    "name": request.user.company.name,
                    "slug": request.user.company.slug,
                    "company_type": request.user.company.company_type,
                    "subscription_plan": request.user.company.subscription_plan,
                    "subscription_status": request.user.company.subscription_status,
                },
                "phase_note": (
                    "Client portal tenant foundation active. Job requests and shared candidate "
                    "review unlock in Phase 2 & Phase 8."
                ),
            },
            status=status.HTTP_200_OK,
        )


class CandidatePortalSummaryView(APIView):
    """Candidate-only summary & DPDP consent endpoint (rejects staff and client tokens)."""

    permission_classes = [IsCandidatePortalUser]

    @extend_schema(
        tags=["Candidate Portal"],
        summary="Candidate Portal authenticated summary",
        responses={200: PortalSummarySerializer},
    )
    def get(self, request):
        consents = ConsentRecord.objects.filter(
            company=request.user.company,
            user=request.user,
        ).order_by("-created_at")[:20]
        return Response(
            {
                "portal_scope": PortalType.CANDIDATE,
                "user": AuthenticatedUserSerializer(request.user).data,
                "company": {
                    "id": request.user.company.id,
                    "name": request.user.company.name,
                    "slug": request.user.company.slug,
                    "company_type": request.user.company.company_type,
                    "subscription_plan": request.user.company.subscription_plan,
                    "subscription_status": request.user.company.subscription_status,
                },
                "consents": ConsentRecordSerializer(consents, many=True).data,
                "phase_note": (
                    "Candidate portal tenant foundation active. Applications, tests, and "
                    "interviews, offers, and onboarding unlock in Phases 2–9."
                ),
            },
            status=status.HTTP_200_OK,
        )

    @extend_schema(
        tags=["Candidate Portal"],
        summary="Record or update Candidate DPDP consent",
        request=ConsentSubmitSerializer,
        responses={201: ConsentRecordSerializer},
    )
    def post(self, request):
        serializer = ConsentSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        record = ConsentRecord.objects.create(
            company=request.user.company,
            user=request.user,
            consent_type=serializer.validated_data["consent_type"],
            accepted=serializer.validated_data["accepted"],
            policy_version=serializer.validated_data["policy_version"],
            ip_address=request.META.get("REMOTE_ADDR"),
            user_agent=request.META.get("HTTP_USER_AGENT", "")[:255],
        )
        record_audit_event(
            company=request.user.company,
            actor_user=request.user,
            action="consent.recorded",
            module="privacy",
            target_type="ConsentRecord",
            target_id=str(record.id),
            metadata={
                "consent_type": record.consent_type,
                "accepted": record.accepted,
            },
            request=request,
        )
        return Response(ConsentRecordSerializer(record).data, status=status.HTTP_201_CREATED)
