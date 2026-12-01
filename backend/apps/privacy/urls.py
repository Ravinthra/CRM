"""URL routing for DPDP Privacy Governance, Retention Purge & Candidate Data Rights."""

from __future__ import annotations

from django.urls import path

from apps.privacy.views import (
    CandidateDPDPDeleteView,
    CandidateDPDPExportView,
    PrivacyGovernanceStatusView,
    TriggerRetentionPurgeView,
)

urlpatterns = [
    path("privacy/status/", PrivacyGovernanceStatusView.as_view(), name="privacy-status"),
    path("privacy/retention/purge/", TriggerRetentionPurgeView.as_view(), name="privacy-purge"),
    path(
        "candidate/privacy/export/",
        CandidateDPDPExportView.as_view(),
        name="candidate-privacy-export",
    ),
    path(
        "candidate/privacy/delete-request/",
        CandidateDPDPDeleteView.as_view(),
        name="candidate-privacy-delete",
    ),
]
