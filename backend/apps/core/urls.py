"""Core app URL routing including OpenAPI-documented scheduler job routes."""

from django.urls import path

from apps.core.job_views import (
    ScheduledNoShowJobView,
    ScheduledOfferExpiryJobView,
    ScheduledRecordingCleanupJobView,
    ScheduledRemindersJobView,
    ScheduledScreeningJobView,
)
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
    path(
        "scheduler/jobs/screening/",
        ScheduledScreeningJobView.as_view(),
        name="api-job-screening",
    ),
    path(
        "scheduler/jobs/reminders/",
        ScheduledRemindersJobView.as_view(),
        name="api-job-reminders",
    ),
    path(
        "scheduler/jobs/no-show/",
        ScheduledNoShowJobView.as_view(),
        name="api-job-no-show",
    ),
    path(
        "scheduler/jobs/offer-expiry/",
        ScheduledOfferExpiryJobView.as_view(),
        name="api-job-offer-expiry",
    ),
    path(
        "scheduler/jobs/recording-cleanup/",
        ScheduledRecordingCleanupJobView.as_view(),
        name="api-job-recording-cleanup",
    ),
]
