"""URL routing for M4 Question Bank, Aptitude Builder, Invites, Candidate Test Room & Proctoring."""

from django.urls import path

from apps.aptitude.views import (
    AptitudeTestInviteView,
    AptitudeTestListCreateView,
    CandidateAttemptAnswerView,
    CandidateAttemptDetailView,
    CandidateAttemptListView,
    CandidateAttemptStartView,
    CandidateAttemptSubmitView,
    CandidateAttemptViolationView,
    ProctoringAttemptDetailView,
    ProctoringAttemptListView,
    ProctoringAttemptReviewView,
    ProctoringViolationEvidenceView,
    QuestionBulkImportView,
    QuestionDetailView,
    QuestionListCreateView,
)

urlpatterns = [
    path("aptitude/questions/", QuestionListCreateView.as_view(), name="aptitude-questions"),
    path(
        "aptitude/questions/import/",
        QuestionBulkImportView.as_view(),
        name="aptitude-questions-import",
    ),
    path(
        "aptitude/questions/<uuid:question_id>/",
        QuestionDetailView.as_view(),
        name="aptitude-question-detail",
    ),
    path("aptitude/tests/", AptitudeTestListCreateView.as_view(), name="aptitude-tests"),
    path(
        "aptitude/tests/<uuid:test_id>/invite/",
        AptitudeTestInviteView.as_view(),
        name="aptitude-test-invite",
    ),
    path(
        "proctoring/attempts/",
        ProctoringAttemptListView.as_view(),
        name="proctoring-attempts-list",
    ),
    path(
        "proctoring/attempts/<uuid:attempt_id>/",
        ProctoringAttemptDetailView.as_view(),
        name="proctoring-attempt-detail",
    ),
    path(
        "proctoring/attempts/<uuid:attempt_id>/review/",
        ProctoringAttemptReviewView.as_view(),
        name="proctoring-attempt-review",
    ),
    path(
        "proctoring/violations/<uuid:violation_id>/evidence/",
        ProctoringViolationEvidenceView.as_view(),
        name="proctoring-violation-evidence",
    ),
    path(
        "candidate/aptitude/attempts/",
        CandidateAttemptListView.as_view(),
        name="candidate-aptitude-attempts",
    ),
    path(
        "candidate/aptitude/attempts/<uuid:attempt_id>/",
        CandidateAttemptDetailView.as_view(),
        name="candidate-aptitude-detail",
    ),
    path(
        "candidate/aptitude/attempts/<uuid:attempt_id>/start/",
        CandidateAttemptStartView.as_view(),
        name="candidate-aptitude-start",
    ),
    path(
        "candidate/aptitude/attempts/<uuid:attempt_id>/answers/",
        CandidateAttemptAnswerView.as_view(),
        name="candidate-aptitude-answer",
    ),
    path(
        "candidate/aptitude/attempts/<uuid:attempt_id>/violations/",
        CandidateAttemptViolationView.as_view(),
        name="candidate-aptitude-violation",
    ),
    path(
        "candidate/aptitude/attempts/<uuid:attempt_id>/submit/",
        CandidateAttemptSubmitView.as_view(),
        name="candidate-aptitude-submit",
    ),
]
