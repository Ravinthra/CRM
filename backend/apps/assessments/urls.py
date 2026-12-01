"""URL routing for M6 Round 2 Coding & Practical Assessments."""

from django.urls import path

from apps.assessments.views import (
    AssessmentAssignmentDetailView,
    AssessmentAssignmentListCreateView,
    CandidateAssessmentDetailView,
    CandidateAssessmentIntegrityEventView,
    CandidateAssessmentListView,
    CandidateAssessmentRunSampleView,
    CandidateAssessmentStartView,
    CandidateAssessmentSubmitView,
    CodingProblemListCreateView,
    RoleAssessmentListCreateView,
)

urlpatterns = [
    path(
        "assessments/problems/",
        CodingProblemListCreateView.as_view(),
        name="assessments-problems-list",
    ),
    path(
        "assessments/",
        RoleAssessmentListCreateView.as_view(),
        name="assessments-list",
    ),
    path(
        "assessments/assignments/",
        AssessmentAssignmentListCreateView.as_view(),
        name="assessments-assignments-list",
    ),
    path(
        "assessments/assignments/<uuid:attempt_id>/",
        AssessmentAssignmentDetailView.as_view(),
        name="assessments-assignment-detail",
    ),
    path(
        "candidate/assessments/",
        CandidateAssessmentListView.as_view(),
        name="candidate-assessments-list",
    ),
    path(
        "candidate/assessments/<uuid:attempt_id>/",
        CandidateAssessmentDetailView.as_view(),
        name="candidate-assessment-detail",
    ),
    path(
        "candidate/assessments/<uuid:attempt_id>/start/",
        CandidateAssessmentStartView.as_view(),
        name="candidate-assessment-start",
    ),
    path(
        "candidate/assessments/<uuid:attempt_id>/run/",
        CandidateAssessmentRunSampleView.as_view(),
        name="candidate-assessment-run",
    ),
    path(
        "candidate/assessments/<uuid:attempt_id>/integrity-event/",
        CandidateAssessmentIntegrityEventView.as_view(),
        name="candidate-assessment-integrity",
    ),
    path(
        "candidate/assessments/<uuid:attempt_id>/submit/",
        CandidateAssessmentSubmitView.as_view(),
        name="candidate-assessment-submit",
    ),
]
