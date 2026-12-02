"""URL routing for M7 Offer Letters, Passkey Acceptance & Onboarding."""

from __future__ import annotations

from django.urls import path

from apps.offers.views import (
    CandidateOfferPasskeyOptionsView,
    CandidateOfferPDFDownloadView,
    CandidateOfferRespondView,
    CandidateOffersListView,
    CandidateOnboardingChecklistView,
    CandidateOnboardingDocUploadView,
    ClientPortalOffersView,
    NextBestCandidatesView,
    OfferApproveView,
    OfferDetailView,
    OfferExpirySweepView,
    OfferListCreateView,
    OfferPDFDownloadView,
    OfferSendView,
    OfferSubmitForApprovalView,
    OfferTemplateListCreateView,
    OnboardingQueueListView,
    StaffConfirmJoiningView,
    StaffOnboardingDocDownloadView,
    StaffOnboardingDocReviewView,
    StaffSendJoiningReminderView,
)

urlpatterns = [
    # Staff Offers & Templates
    path("offers/templates/", OfferTemplateListCreateView.as_view(), name="offer-templates"),
    path("offers/", OfferListCreateView.as_view(), name="offers-list-create"),
    path("offers/run-expiry-sweep/", OfferExpirySweepView.as_view(), name="offers-expiry-sweep"),
    path(
        "offers/next-candidates/<uuid:job_id>/",
        NextBestCandidatesView.as_view(),
        name="offers-next-candidates",
    ),
    path("offers/<uuid:offer_id>/", OfferDetailView.as_view(), name="offer-detail"),
    path(
        "offers/<uuid:offer_id>/submit/",
        OfferSubmitForApprovalView.as_view(),
        name="offer-submit",
    ),
    path("offers/<uuid:offer_id>/approve/", OfferApproveView.as_view(), name="offer-approve"),
    path("offers/<uuid:offer_id>/send/", OfferSendView.as_view(), name="offer-send"),
    path("offers/<uuid:offer_id>/pdf/", OfferPDFDownloadView.as_view(), name="offer-pdf"),
    # Staff Onboarding & Document Verification
    path("onboarding/", OnboardingQueueListView.as_view(), name="onboarding-list"),
    path(
        "onboarding/send-reminders/",
        StaffSendJoiningReminderView.as_view(),
        name="onboarding-send-reminders",
    ),
    path(
        "onboarding/documents/<uuid:doc_id>/download/",
        StaffOnboardingDocDownloadView.as_view(),
        name="onboarding-doc-download",
    ),
    path(
        "onboarding/documents/<uuid:doc_id>/review/",
        StaffOnboardingDocReviewView.as_view(),
        name="onboarding-doc-review",
    ),
    path(
        "onboarding/<uuid:onboarding_id>/joining/",
        StaffConfirmJoiningView.as_view(),
        name="onboarding-confirm-joining",
    ),
    # Client Portal Offer & Joining Visibility
    path("client/offers/", ClientPortalOffersView.as_view(), name="client-offers"),
    # Candidate Portal Offer Acceptance & 7-Doc Onboarding
    path("candidate/offers/", CandidateOffersListView.as_view(), name="candidate-offers"),
    path(
        "candidate/offers/<uuid:offer_id>/pdf/",
        CandidateOfferPDFDownloadView.as_view(),
        name="candidate-offer-pdf",
    ),
    path(
        "candidate/offers/<uuid:offer_id>/passkey/options/",
        CandidateOfferPasskeyOptionsView.as_view(),
        name="candidate-offer-passkey-options",
    ),
    path(
        "candidate/offers/<uuid:offer_id>/respond/",
        CandidateOfferRespondView.as_view(),
        name="candidate-offer-respond",
    ),
    path(
        "candidate/onboarding/",
        CandidateOnboardingChecklistView.as_view(),
        name="candidate-onboarding-list",
    ),
    path(
        "candidate/onboarding/documents/<uuid:doc_id>/upload/",
        CandidateOnboardingDocUploadView.as_view(),
        name="candidate-onboarding-doc-upload",
    ),
]
