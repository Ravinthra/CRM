"""Accounts and portal authentication URL routing."""

from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from apps.accounts.views import (
    AuthMeView,
    CandidateOTPRequestView,
    CandidateOTPVerifyView,
    CandidatePortalSummaryView,
    ClientOTPRequestView,
    ClientOTPVerifyView,
    ClientPortalSummaryView,
    LogoutView,
    StaffLoginView,
)

urlpatterns = [
    path("auth/staff/login/", StaffLoginView.as_view(), name="staff-login"),
    path("auth/token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("auth/logout/", LogoutView.as_view(), name="auth-logout"),
    path("auth/me/", AuthMeView.as_view(), name="auth-me"),
    path("auth/client/otp/request/", ClientOTPRequestView.as_view(), name="client-otp-request"),
    path("auth/client/otp/verify/", ClientOTPVerifyView.as_view(), name="client-otp-verify"),
    path(
        "auth/candidate/otp/request/",
        CandidateOTPRequestView.as_view(),
        name="candidate-otp-request",
    ),
    path(
        "auth/candidate/otp/verify/",
        CandidateOTPVerifyView.as_view(),
        name="candidate-otp-verify",
    ),
    path("client/portal/summary/", ClientPortalSummaryView.as_view(), name="client-portal-summary"),
    path(
        "candidate/portal/summary/",
        CandidatePortalSummaryView.as_view(),
        name="candidate-portal-summary",
    ),
]
