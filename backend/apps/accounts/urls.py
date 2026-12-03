"""Accounts and portal authentication URL routing (Zero OTP)."""

from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from apps.accounts.views import (
    AuthMeView,
    CandidatePasswordLoginView,
    CandidatePortalSummaryView,
    CandidateRegisterView,
    ClientPasswordLoginView,
    ClientPortalSummaryView,
    LogoutView,
    PasskeyDeleteView,
    PasskeyListView,
    PasskeyLoginOptionsView,
    PasskeyLoginVerifyView,
    PasskeyRegisterOptionsView,
    PasskeyRegisterVerifyView,
    SetupCodeRedeemView,
    StaffLoginView,
    TOTPConfirmView,
    TOTPLoginVerifyView,
    TOTPSetupView,
)

urlpatterns = [
    path("auth/staff/login/", StaffLoginView.as_view(), name="staff-login"),
    path("auth/client/login/", ClientPasswordLoginView.as_view(), name="client-login"),
    path("auth/candidate/register/", CandidateRegisterView.as_view(), name="candidate-register"),
    path("auth/candidate/login/", CandidatePasswordLoginView.as_view(), name="candidate-login"),
    path("auth/setup/complete/", SetupCodeRedeemView.as_view(), name="auth-setup-complete"),
    path("auth/passkey/list/", PasskeyListView.as_view(), name="passkey-list"),
    path(
        "auth/passkey/<uuid:passkey_id>/",
        PasskeyDeleteView.as_view(),
        name="passkey-delete",
    ),
    path(
        "auth/passkey/register/options/",
        PasskeyRegisterOptionsView.as_view(),
        name="passkey-register-options",
    ),
    path(
        "auth/passkey/register/verify/",
        PasskeyRegisterVerifyView.as_view(),
        name="passkey-register-verify",
    ),
    path(
        "auth/passkey/login/options/",
        PasskeyLoginOptionsView.as_view(),
        name="passkey-login-options",
    ),
    path(
        "auth/passkey/login/verify/",
        PasskeyLoginVerifyView.as_view(),
        name="passkey-login-verify",
    ),
    path("auth/totp/setup/", TOTPSetupView.as_view(), name="totp-setup"),
    path("auth/totp/confirm/", TOTPConfirmView.as_view(), name="totp-confirm"),
    path("auth/totp/login/verify/", TOTPLoginVerifyView.as_view(), name="totp-login-verify"),
    path("auth/token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("auth/logout/", LogoutView.as_view(), name="auth-logout"),
    path("auth/me/", AuthMeView.as_view(), name="auth-me"),
    path("client/portal/summary/", ClientPortalSummaryView.as_view(), name="client-portal-summary"),
    path(
        "candidate/portal/summary/",
        CandidatePortalSummaryView.as_view(),
        name="candidate-portal-summary",
    ),
]
