"""Root URL configuration including OpenAPI 3 / Swagger UI, API v1 & /jobs/* routes."""

from django.urls import include, path, re_path
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)

from apps.core.job_views import (
    ScheduledNoShowJobView,
    ScheduledOfferExpiryJobView,
    ScheduledRecordingCleanupJobView,
    ScheduledRemindersJobView,
    ScheduledScreeningJobView,
)

urlpatterns = [
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
    # Protected pg_cron / Azure cron endpoints (accept optional trailing slash without 301)
    re_path(r"^jobs/screening/?$", ScheduledScreeningJobView.as_view(), name="job-screening"),
    re_path(r"^jobs/reminders/?$", ScheduledRemindersJobView.as_view(), name="job-reminders"),
    re_path(r"^jobs/no-show/?$", ScheduledNoShowJobView.as_view(), name="job-no-show"),
    re_path(
        r"^jobs/offer-expiry/?$",
        ScheduledOfferExpiryJobView.as_view(),
        name="job-offer-expiry",
    ),
    re_path(
        r"^jobs/recording-cleanup/?$",
        ScheduledRecordingCleanupJobView.as_view(),
        name="job-recording-cleanup",
    ),
    path("api/v1/", include("apps.core.urls")),
    path("api/v1/", include("apps.accounts.urls")),
    path("api/v1/", include("apps.rbac.urls")),
    path("api/v1/", include("apps.tenants.urls")),
    path("api/v1/", include("apps.ai_gateway.urls")),
    path("api/v1/", include("apps.candidates.urls")),
    path("api/v1/", include("apps.jobs.urls")),
    path("api/v1/", include("apps.chatbot.urls")),
    path("api/v1/", include("apps.aptitude.urls")),
    path("api/v1/", include("apps.interviews.urls")),
    path("api/v1/", include("apps.assessments.urls")),
    path("api/v1/", include("apps.hiring.urls")),
    path("api/v1/", include("apps.offers.urls")),
    path("api/v1/", include("apps.analytics.urls")),
    path("api/v1/", include("apps.privacy.urls")),
]
