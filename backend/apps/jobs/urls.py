"""URL routes for M2 Jobs, Career Pages, Feeds, Applications & Ingestion."""

from django.urls import path

from apps.jobs.views import (
    ApplicationCVDownloadView,
    ApplicationStatusUpdateView,
    BulkCVUploadView,
    CandidatePortalApplicationsView,
    ClientPortalJobApproveView,
    ClientPortalJobsListView,
    CompanyApplicationsListView,
    EmailApplicationIngestionView,
    JobApplicationsListView,
    JobApprovePublishView,
    JobDetailView,
    JobListCreateView,
    JobSourceListCreateView,
    JobStatusUpdateView,
    JobSubmitApprovalView,
    PublicCareerApplyView,
    PublicCareerJobDetailView,
    PublicCareerJobsListView,
    PublicJobFeedJSONView,
    PublicJobFeedXMLView,
    StaffReferralApplicationView,
)

urlpatterns = [
    # Staff Jobs & Sources
    path("jobs/", JobListCreateView.as_view(), name="jobs-list-create"),
    path("jobs/sources/", JobSourceListCreateView.as_view(), name="job-sources"),
    path("jobs/ingest/email/", EmailApplicationIngestionView.as_view(), name="jobs-ingest-email"),
    path("jobs/<uuid:job_id>/", JobDetailView.as_view(), name="job-detail"),
    path(
        "jobs/<uuid:job_id>/submit-approval/",
        JobSubmitApprovalView.as_view(),
        name="job-submit-approval",
    ),
    path("jobs/<uuid:job_id>/approve/", JobApprovePublishView.as_view(), name="job-approve"),
    path("jobs/<uuid:job_id>/status/", JobStatusUpdateView.as_view(), name="job-status-update"),
    path(
        "jobs/<uuid:job_id>/applications/",
        JobApplicationsListView.as_view(),
        name="job-applications",
    ),
    path(
        "jobs/<uuid:job_id>/applications/referral/",
        StaffReferralApplicationView.as_view(),
        name="job-application-referral",
    ),
    path(
        "jobs/<uuid:job_id>/applications/bulk-upload/",
        BulkCVUploadView.as_view(),
        name="job-applications-bulk-upload",
    ),
    # Staff Applications & Private CV Downloads
    path("applications/", CompanyApplicationsListView.as_view(), name="company-applications"),
    path(
        "applications/<uuid:application_id>/status/",
        ApplicationStatusUpdateView.as_view(),
        name="application-status-update",
    ),
    path(
        "applications/<uuid:application_id>/cv/",
        ApplicationCVDownloadView.as_view(),
        name="application-cv-download",
    ),
    # Public Career Pages & Job Feeds (tenant-slug scoped)
    path(
        "careers/<slug:company_slug>/jobs/",
        PublicCareerJobsListView.as_view(),
        name="public-career-jobs",
    ),
    path(
        "careers/<slug:company_slug>/jobs/<slug:job_slug>/",
        PublicCareerJobDetailView.as_view(),
        name="public-career-job-detail",
    ),
    path(
        "careers/<slug:company_slug>/jobs/<slug:job_slug>/apply/",
        PublicCareerApplyView.as_view(),
        name="public-career-apply",
    ),
    path(
        "careers/<slug:company_slug>/feeds/jobs.json",
        PublicJobFeedJSONView.as_view(),
        name="public-job-feed-json",
    ),
    path(
        "careers/<slug:company_slug>/feeds/jobs.xml",
        PublicJobFeedXMLView.as_view(),
        name="public-job-feed-xml",
    ),
    # Client & Candidate Portal M2 Extensions
    path("client/jobs/", ClientPortalJobsListView.as_view(), name="client-jobs-list"),
    path(
        "client/jobs/<uuid:job_id>/approve/",
        ClientPortalJobApproveView.as_view(),
        name="client-job-approve",
    ),
    path(
        "candidate/portal/applications/",
        CandidatePortalApplicationsView.as_view(),
        name="candidate-portal-applications",
    ),
]
