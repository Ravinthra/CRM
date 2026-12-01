"""Root URL configuration including OpenAPI 3 / Swagger UI and API v1 routes."""

from django.urls import include, path
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)

urlpatterns = [
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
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
