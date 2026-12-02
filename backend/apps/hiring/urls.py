"""URL routing for M7 Client Portal, Candidate Sharing, Hire Confidence & HR Decisions."""

from __future__ import annotations

from django.urls import path

from apps.hiring.views import (
    ApplicationFullHistoryView,
    ClientOrganizationListCreateView,
    ClientPortalJobRequestsView,
    ClientPortalSharedCandidateDecisionView,
    ClientPortalSharedCandidateDetailView,
    ClientPortalSharedCandidatesView,
    ClientPortalSharedRecordingView,
    GenerateHireConfidenceReportView,
    HRApplicationsSummaryView,
    HRFinalDecisionView,
    HRInterviewListCreateView,
    RecruiterClientUserProvisionView,
    StaffClientJobRequestsView,
    StaffConvertClientJobRequestView,
    StaffSharedCandidatesView,
    StaffSharedCandidateUpdateView,
)

urlpatterns = [
    # Client Portal (strictly IsClientPortalUser)
    path(
        "client/job-requests/",
        ClientPortalJobRequestsView.as_view(),
        name="client-job-requests",
    ),
    path(
        "client/shared-candidates/",
        ClientPortalSharedCandidatesView.as_view(),
        name="client-shared-candidates",
    ),
    path(
        "client/shared-candidates/<uuid:share_id>/",
        ClientPortalSharedCandidateDetailView.as_view(),
        name="client-shared-candidate-detail",
    ),
    path(
        "client/shared-candidates/<uuid:share_id>/recording/",
        ClientPortalSharedRecordingView.as_view(),
        name="client-shared-candidate-recording",
    ),
    path(
        "client/shared-candidates/<uuid:share_id>/decision/",
        ClientPortalSharedCandidateDecisionView.as_view(),
        name="client-shared-candidate-decision",
    ),
    # Staff Hiring, Client Sharing & HR Decision
    path(
        "hiring/clients/",
        ClientOrganizationListCreateView.as_view(),
        name="hiring-clients",
    ),
    path(
        "hiring/clients/<uuid:client_id>/users/",
        RecruiterClientUserProvisionView.as_view(),
        name="hiring-client-users",
    ),
    path(
        "hiring/job-requests/",
        StaffClientJobRequestsView.as_view(),
        name="hiring-job-requests",
    ),
    path(
        "hiring/job-requests/<uuid:request_id>/convert/",
        StaffConvertClientJobRequestView.as_view(),
        name="hiring-job-request-convert",
    ),
    path(
        "hiring/shared-candidates/",
        StaffSharedCandidatesView.as_view(),
        name="hiring-shared-candidates",
    ),
    path(
        "hiring/shared-candidates/<uuid:share_id>/",
        StaffSharedCandidateUpdateView.as_view(),
        name="hiring-shared-candidate-update",
    ),
    path(
        "hiring/applications/",
        HRApplicationsSummaryView.as_view(),
        name="hiring-applications",
    ),
    path(
        "hiring/applications/<uuid:application_id>/history/",
        ApplicationFullHistoryView.as_view(),
        name="hiring-application-history",
    ),
    path(
        "hiring/applications/<uuid:application_id>/hire-confidence/",
        GenerateHireConfidenceReportView.as_view(),
        name="hiring-application-confidence",
    ),
    path(
        "hiring/hr-interviews/",
        HRInterviewListCreateView.as_view(),
        name="hiring-hr-interviews",
    ),
    path(
        "hiring/applications/<uuid:application_id>/decision/",
        HRFinalDecisionView.as_view(),
        name="hiring-application-decision",
    ),
]
