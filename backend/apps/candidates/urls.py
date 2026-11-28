"""URL routing for Candidates, Talent Pool, Timelines, and AI Screening."""

from django.urls import path

from apps.candidates.views import (
    ApplicationScreenView,
    CandidateDetailView,
    CandidateListView,
    CandidateTalentPoolView,
    CandidateTimelineView,
    FlaggedScreeningListView,
    JobScreenBatchView,
    JobScreeningCompareView,
    JobScreeningListView,
    ScreeningOverrideView,
    TalentPoolListView,
)

urlpatterns = [
    path("candidates/", CandidateListView.as_view(), name="candidates-list"),
    path("candidates/talent-pool/", TalentPoolListView.as_view(), name="talent-pool-list"),
    path("candidates/<uuid:candidate_id>/", CandidateDetailView.as_view(), name="candidate-detail"),
    path(
        "candidates/<uuid:candidate_id>/timeline/",
        CandidateTimelineView.as_view(),
        name="candidate-timeline",
    ),
    path(
        "candidates/<uuid:candidate_id>/talent-pool/",
        CandidateTalentPoolView.as_view(),
        name="candidate-talent-pool",
    ),
    path(
        "applications/<uuid:application_id>/screen/",
        ApplicationScreenView.as_view(),
        name="application-screen",
    ),
    path(
        "jobs/<uuid:job_id>/screen-all/",
        JobScreenBatchView.as_view(),
        name="job-screen-all",
    ),
    path(
        "jobs/<uuid:job_id>/screening/",
        JobScreeningListView.as_view(),
        name="job-screening-list",
    ),
    path(
        "jobs/<uuid:job_id>/screening/compare/",
        JobScreeningCompareView.as_view(),
        name="job-screening-compare",
    ),
    path(
        "screening/flagged/",
        FlaggedScreeningListView.as_view(),
        name="screening-flagged-list",
    ),
    path(
        "screening/<uuid:screening_id>/override/",
        ScreeningOverrideView.as_view(),
        name="screening-override",
    ),
]
