"""Core app URL routing."""

from django.urls import path

from apps.core.views import HealthLiveView, HealthReadyView, SystemDiagnosticsView

urlpatterns = [
    path("health/", HealthLiveView.as_view(), name="health-live"),
    path("health/ready/", HealthReadyView.as_view(), name="health-ready"),
    path("system/status/", SystemDiagnosticsView.as_view(), name="system-status"),
]
