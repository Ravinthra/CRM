"""Core app URL routing."""

from django.urls import path

from apps.core.views import (
    DeploymentReadinessView,
    HealthLiveView,
    HealthReadyView,
    SystemDiagnosticsView,
)

urlpatterns = [
    path("health/", HealthLiveView.as_view(), name="health-live"),
    path("health/ready/", HealthReadyView.as_view(), name="health-ready"),
    path("system/status/", SystemDiagnosticsView.as_view(), name="system-status"),
    path(
        "system/deployment-readiness/",
        DeploymentReadinessView.as_view(),
        name="system-deployment-readiness",
    ),
]
