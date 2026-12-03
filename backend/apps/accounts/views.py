"""Authentication & Portal isolation API views (Password + Passkey + TOTP + Setup Codes).

Zero email/SMS/WhatsApp OTP endpoints exist.
"""

from __future__ import annotations

from django.contrib.auth.models import update_last_login
from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import (
    ConsentRecord,
    PasskeyCredential,
    PortalType,
    User,
    WebAuthnChallenge,
)
from apps.accounts.serializers import (
    AuthenticatedUserSerializer,
    AuthTokenResponseSerializer,
    CandidateRegisterSerializer,
    ConsentRecordSerializer,
    ConsentSubmitSerializer,
    LogoutRequestSerializer,
    PasskeyCredentialSerializer,
    PasskeyLoginOptionsSerializer,
    PasskeyLoginVerifySerializer,
    PasskeyRegisterVerifySerializer,
    PortalPasswordLoginSerializer,
    PortalSummarySerializer,
    SetupCodeRedeemSerializer,
    StaffLoginRequestSerializer,
    TOTPCodeSerializer,
    TOTPLoginVerifySerializer,
)
from apps.accounts.services import (
    begin_passkey_authentication,
    begin_passkey_registration,
    begin_totp_setup,
    complete_passkey_authentication,
    complete_passkey_registration,
    confirm_totp_setup,
    issue_mfa_step_token,
    redeem_setup_code,
    register_candidate_account,
    user_has_mfa,
    verify_mfa_step_token,
    verify_user_totp,
)
from apps.accounts.tokens import issue_portal_tokens
from apps.rbac.permissions import IsCandidatePortalUser, IsClientPortalUser
from apps.tenants.models import Company
from apps.tenants.services import _client_ip, record_audit_event


def _complete_login_response(user: User, request, action: str) -> Response:
    update_last_login(None, user)
    tokens = issue_portal_tokens(user, user.portal_type)
    record_audit_event(
        company=user.company,
        actor_user=user,
        action=action,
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
            "mfa_required": False,
        },
        status=status.HTTP_200_OK,
    )


def _mfa_challenge_response(user: User) -> Response:
    methods: list[str] = []
    if user.passkeys.filter(is_active=True).exists():
        methods.append("passkey")
    if user.totp_enabled:
        methods.append("totp")
    return Response(
        {
            "mfa_required": True,
            "mfa_token": issue_mfa_step_token(user),
            "mfa_methods": methods,
            "portal_scope": user.portal_type,
        },
        status=status.HTTP_200_OK,
    )


class StaffLoginView(APIView):
    """Authenticate Staff or Platform Super Admin with password (+ passkey/TOTP MFA)."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "auth_login"

    @extend_schema(
        tags=["Auth"],
        summary="Staff & Super Admin password login (with Passkey / TOTP MFA when enrolled)",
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
        totp_code = (serializer.validated_data.get("totp_code") or "").strip()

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

        if user_has_mfa(user):
            if totp_code:
                if not verify_user_totp(user=user, code=totp_code):
                    return Response(
                        {"detail": "Invalid authenticator code."},
                        status=status.HTTP_401_UNAUTHORIZED,
                    )
            else:
                return _mfa_challenge_response(user)

        return _complete_login_response(user, request, "auth.staff_login")


class CandidateRegisterView(APIView):
    """Candidate Portal career-page registration with email + password + DPDP consent."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "auth_register"

    @extend_schema(
        tags=["Candidate Portal Auth"],
        summary="Register Candidate Portal account with password and DPDP consent",
        request=CandidateRegisterSerializer,
        responses={201: AuthTokenResponseSerializer},
        auth=[],
    )
    def post(self, request):
        serializer = CandidateRegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        company = Company.objects.filter(slug=data["company_slug"], is_active=True).first()
        if company is None:
            return Response(
                {"detail": "Active company workspace not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        user, err = register_candidate_account(
            company=company,
            email=data["email"],
            full_name=data["full_name"],
            password=data["password"],
            phone=data.get("phone", ""),
            consent_accepted=data["consent_accepted"],
            request=request,
        )
        if user is None:
            return Response({"detail": err}, status=status.HTTP_400_BAD_REQUEST)
        tokens = issue_portal_tokens(user, PortalType.CANDIDATE)
        return Response(
            {
                **tokens,
                "portal_scope": PortalType.CANDIDATE,
                "user": AuthenticatedUserSerializer(user).data,
                "mfa_required": False,
            },
            status=status.HTTP_201_CREATED,
        )


class CandidatePasswordLoginView(APIView):
    """Candidate Portal login with email + password (+ passkey/TOTP MFA when enrolled)."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "auth_login"

    @extend_schema(
        tags=["Candidate Portal Auth"],
        summary="Candidate Portal password login",
        request=PortalPasswordLoginSerializer,
        responses={200: AuthTokenResponseSerializer},
        auth=[],
    )
    def post(self, request):
        serializer = PortalPasswordLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        company = Company.objects.filter(slug=data["company_slug"], is_active=True).first()
        user = (
            User.objects.select_related("company")
            .filter(
                company=company,
                email=data["email"].strip().lower(),
                portal_type=PortalType.CANDIDATE,
                is_active=True,
            )
            .first()
            if company is not None
            else None
        )
        if user is None or not user.check_password(data["password"]):
            return Response(
                {"detail": "Invalid candidate email, password, or company."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if data.get("consent_accepted"):
            ConsentRecord.objects.create(
                company=company,
                user=user,
                consent_type=ConsentRecord.ConsentType.DATA_USE,
                accepted=True,
                ip_address=_client_ip(request),
                user_agent=(request.META.get("HTTP_USER_AGENT", "")[:255] if request else ""),
            )

        totp_code = (data.get("totp_code") or "").strip()
        if user_has_mfa(user):
            if totp_code:
                if not verify_user_totp(user=user, code=totp_code):
                    return Response(
                        {"detail": "Invalid authenticator code."},
                        status=status.HTTP_401_UNAUTHORIZED,
                    )
            else:
                return _mfa_challenge_response(user)

        return _complete_login_response(user, request, "auth.candidate_login")


class ClientPasswordLoginView(APIView):
    """Agency Client Portal login with email + password (+ passkey/TOTP MFA when enrolled)."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "auth_login"

    @extend_schema(
        tags=["Client Portal Auth"],
        summary="Client Portal password login",
        request=PortalPasswordLoginSerializer,
        responses={200: AuthTokenResponseSerializer},
        auth=[],
    )
    def post(self, request):
        serializer = PortalPasswordLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        company = Company.objects.filter(slug=data["company_slug"], is_active=True).first()
        user = (
            User.objects.select_related("company")
            .filter(
                company=company,
                email=data["email"].strip().lower(),
                portal_type=PortalType.CLIENT,
                is_active=True,
            )
            .first()
            if company is not None
            else None
        )
        if user is None or not user.check_password(data["password"]):
            return Response(
                {"detail": "Invalid client email, password, or company."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        totp_code = (data.get("totp_code") or "").strip()
        if user_has_mfa(user):
            if totp_code:
                if not verify_user_totp(user=user, code=totp_code):
                    return Response(
                        {"detail": "Invalid authenticator code."},
                        status=status.HTTP_401_UNAUTHORIZED,
                    )
            else:
                return _mfa_challenge_response(user)

        return _complete_login_response(user, request, "auth.client_login")


class SetupCodeRedeemView(APIView):
    """Redeem a 24-hour direct setup code (Staff or Client), set password, and return JWT."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "setup_redeem"

    @extend_schema(
        tags=["Auth"],
        summary="Redeem 24-hour direct one-time setup code and set password",
        request=SetupCodeRedeemSerializer,
        responses={200: AuthTokenResponseSerializer},
        auth=[],
    )
    def post(self, request):
        serializer = SetupCodeRedeemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        slug = (data.get("company_slug") or "").strip()
        company = Company.objects.filter(slug=slug, is_active=True).first() if slug else None
        if slug and company is None:
            return Response(
                {"detail": "Company workspace not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        user, err = redeem_setup_code(
            company=company,
            email=data["email"],
            portal_scope=data["portal_scope"],
            setup_code=data["setup_code"],
            new_password=data["new_password"],
            request=request,
        )
        if user is None:
            return Response({"detail": err}, status=status.HTTP_400_BAD_REQUEST)
        return _complete_login_response(user, request, "auth.setup_completed")


class PasskeyRegisterOptionsView(APIView):
    """Authenticated: generate WebAuthn registration options via py_webauthn."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Passkeys & TOTP"],
        summary="Start WebAuthn passkey registration",
        request=None,
        responses={200: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        data = begin_passkey_registration(user=request.user)
        return Response(data, status=status.HTTP_200_OK)


class PasskeyRegisterVerifyView(APIView):
    """Authenticated: verify WebAuthn registration credential and save PasskeyCredential."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Passkeys & TOTP"],
        summary="Complete WebAuthn passkey registration",
        request=PasskeyRegisterVerifySerializer,
        responses={201: PasskeyCredentialSerializer},
    )
    def post(self, request):
        serializer = PasskeyRegisterVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            pk = complete_passkey_registration(
                user=request.user,
                challenge_id=str(serializer.validated_data["challenge_id"]),
                credential=serializer.validated_data["credential"],
                device_label=serializer.validated_data.get("device_label", ""),
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(PasskeyCredentialSerializer(pk).data, status=status.HTTP_201_CREATED)


class PasskeyListView(APIView):
    """Authenticated: list user's registered passkeys."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Passkeys & TOTP"],
        summary="List own registered passkeys",
        responses={200: PasskeyCredentialSerializer(many=True)},
    )
    def get(self, request):
        items = request.user.passkeys.filter(is_active=True)
        return Response(PasskeyCredentialSerializer(items, many=True).data, status=200)


class PasskeyDeleteView(APIView):
    """Authenticated: deactivate an owned passkey credential."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Passkeys & TOTP"],
        summary="Revoke a registered passkey",
        responses={200: OpenApiTypes.OBJECT},
    )
    def delete(self, request, passkey_id):
        pk = get_object_or_404(PasskeyCredential, id=passkey_id, user=request.user, is_active=True)
        pk.is_active = False
        pk.save(update_fields=["is_active", "updated_at"])
        record_audit_event(
            company=request.user.company,
            actor_user=request.user,
            action="auth.passkey_revoked",
            module="auth",
            target_type="PasskeyCredential",
            target_id=str(pk.id),
            request=request,
        )
        return Response({"detail": "Passkey revoked."}, status=200)


class PasskeyLoginOptionsView(APIView):
    """Generate WebAuthn authentication options for Passkey sign-in or MFA second factor."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "passkey_auth"

    @extend_schema(
        tags=["Passkeys & TOTP"],
        summary="Begin WebAuthn passkey login / MFA verification",
        request=PasskeyLoginOptionsSerializer,
        responses={200: OpenApiTypes.OBJECT},
        auth=[],
    )
    def post(self, request):
        serializer = PasskeyLoginOptionsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        user = None
        if data.get("mfa_token"):
            user = verify_mfa_step_token(data["mfa_token"])
        elif data.get("email"):
            email = data["email"].strip().lower()
            slug = (data.get("company_slug") or "").strip()
            qs = User.objects.select_related("company").filter(
                email=email,
                portal_type=data["portal_scope"],
                is_active=True,
            )
            if slug:
                qs = qs.filter(company__slug=slug)
            users = list(qs)
            if len(users) > 1:
                return Response(
                    {"detail": "Multiple companies match this email. Provide company_slug."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            user = users[0] if users else None

        if user is None:
            return Response(
                {"detail": "No active account found for passkey authentication."},
                status=status.HTTP_404_NOT_FOUND,
            )
        if user.company_id and not user.company.is_active:
            return Response(
                {"detail": "Company workspace is inactive."},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            opts = begin_passkey_authentication(
                user=user,
                purpose=WebAuthnChallenge.Purpose.LOGIN,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_400_BAD_REQUEST)
        return Response(opts, status=status.HTTP_200_OK)


class PasskeyLoginVerifyView(APIView):
    """Verify WebAuthn passkey assertion and issue portal-scoped JWT."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "passkey_auth"

    @extend_schema(
        tags=["Passkeys & TOTP"],
        summary="Verify WebAuthn passkey login and issue JWT",
        request=PasskeyLoginVerifySerializer,
        responses={200: AuthTokenResponseSerializer},
        auth=[],
    )
    def post(self, request):
        serializer = PasskeyLoginVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            user, _ = complete_passkey_authentication(
                challenge_id=str(serializer.validated_data["challenge_id"]),
                credential=serializer.validated_data["credential"],
                expected_purpose=WebAuthnChallenge.Purpose.LOGIN,
                request=request,
            )
        except DjangoValidationError as exc:
            return Response({"detail": exc.messages}, status=status.HTTP_401_UNAUTHORIZED)

        if user.company_id and not user.company.is_active:
            return Response(
                {"detail": "Company workspace is inactive."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if (
            user.portal_type == PortalType.CANDIDATE
            and serializer.validated_data.get("consent_accepted")
        ):
            ConsentRecord.objects.create(
                company=user.company,
                user=user,
                consent_type=ConsentRecord.ConsentType.DATA_USE,
                accepted=True,
                ip_address=_client_ip(request),
                user_agent=(request.META.get("HTTP_USER_AGENT", "")[:255] if request else ""),
            )
        return _complete_login_response(user, request, f"auth.{user.portal_type}_passkey_login")


class TOTPSetupView(APIView):
    """Authenticated: generate pyotp provisioning URI & QR code for authenticator backup."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Passkeys & TOTP"],
        summary="Begin TOTP authenticator app setup (returns QR data URI)",
        request=None,
        responses={200: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        return Response(begin_totp_setup(user=request.user), status=status.HTTP_200_OK)


class TOTPConfirmView(APIView):
    """Authenticated: verify first 6-digit authenticator code to enable TOTP backup."""

    permission_classes = [IsAuthenticated]
    throttle_scope = "totp_verify"

    @extend_schema(
        tags=["Passkeys & TOTP"],
        summary="Confirm and enable TOTP authenticator backup",
        request=TOTPCodeSerializer,
        responses={200: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        serializer = TOTPCodeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ok, err = confirm_totp_setup(
            user=request.user,
            code=serializer.validated_data["code"],
            request=request,
        )
        if not ok:
            return Response({"detail": err}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {"detail": "Authenticator backup enabled.", "totp_enabled": True},
            status=200,
        )


class TOTPLoginVerifyView(APIView):
    """Verify pyotp backup code (either MFA second factor or forgot-password recovery)."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "totp_verify"

    @extend_schema(
        tags=["Passkeys & TOTP"],
        summary="Verify TOTP authenticator code for MFA or backup recovery login",
        request=TOTPLoginVerifySerializer,
        responses={200: AuthTokenResponseSerializer},
        auth=[],
    )
    def post(self, request):
        serializer = TOTPLoginVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = None
        if data.get("mfa_token"):
            user = verify_mfa_step_token(data["mfa_token"])
        elif data.get("email"):
            email = data["email"].strip().lower()
            slug = (data.get("company_slug") or "").strip()
            qs = User.objects.select_related("company").filter(
                email=email,
                portal_type=data["portal_scope"],
                is_active=True,
            )
            if slug:
                qs = qs.filter(company__slug=slug)
            users = list(qs)
            if len(users) > 1:
                return Response(
                    {"detail": "Multiple companies match this email. Provide company_slug."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            user = users[0] if users else None

        if user is None or not verify_user_totp(user=user, code=data["code"]):
            return Response(
                {"detail": "Invalid authenticator code or account."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        if user.company_id and not user.company.is_active:
            return Response(
                {"detail": "Company workspace is inactive."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return _complete_login_response(user, request, f"auth.{user.portal_type}_totp_login")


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
                    "Client portal tenant foundation active. Password, passkey, and TOTP "
                    "authentication enforced cleanly."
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
                    "Candidate portal tenant foundation active. Password, passkey, and "
                    "DPDP consent controls enforced."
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
            ip_address=_client_ip(request),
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
