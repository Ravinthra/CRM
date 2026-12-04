"""Verification tests for the `--showcase` multi-module demo seeder."""

from __future__ import annotations

import os

import pytest
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.accounts.models import ConsentRecord, PasskeyCredential, SetupCodeChallenge, User
from apps.ai_gateway.models import AIEvaluation
from apps.analytics.models import RecruitmentCost
from apps.aptitude.models import AptitudeTest, ProctoringViolation, Question, TestAttempt
from apps.assessments.models import (
    AssessmentAttempt,
    CodeSubmission,
    CodingProblem,
    ExecutionResult,
    PlagiarismFinding,
    RoleAssessment,
)
from apps.candidates.models import Candidate, ScreeningResult, TalentPoolEntry
from apps.chatbot.models import ChatbotMessage, ChatbotSession, WhatsAppWebhookEvent
from apps.core.models import JobExecutionLog
from apps.hiring.models import (
    ClientFeedback,
    ClientJobRequest,
    ClientOrganization,
    HireConfidenceReport,
    HRFeedback,
    HRInterview,
    SharedCandidateRecord,
)
from apps.interviews.models import (
    Interview,
    InterviewerAvailability,
    InterviewRecording,
    InterviewScorecard,
    InterviewTranscript,
)
from apps.jobs.models import Application, ApplicationStatus, EmailIngestionRecord, Job, JobStatus
from apps.offers.models import (
    OfferLetter,
    OfferStatus,
    OfferTemplate,
    OnboardingDocument,
    OnboardingRecord,
)
from apps.privacy.models import CandidateDeletionRequest, RetentionRunLog
from apps.tenants.models import (
    AuditLog,
    MarketplaceWebhookEvent,
    MessageDispatchLog,
    MessageTemplate,
    Notification,
)


@pytest.mark.django_db
def test_seed_synthetic_showcase_populates_every_module_and_is_idempotent() -> None:
    call_command("seed_synthetic_data", "--showcase")

    min_10_models = [
        User,
        SetupCodeChallenge,
        ConsentRecord,
        MessageTemplate,
        Notification,
        AuditLog,
        MessageDispatchLog,
        MarketplaceWebhookEvent,
        JobExecutionLog,
        Job,
        EmailIngestionRecord,
        Candidate,
        TalentPoolEntry,
        Application,
        ScreeningResult,
        ChatbotSession,
        ChatbotMessage,
        WhatsAppWebhookEvent,
        Question,
        AptitudeTest,
        TestAttempt,
        ProctoringViolation,
        InterviewerAvailability,
        Interview,
        InterviewRecording,
        InterviewTranscript,
        InterviewScorecard,
        RoleAssessment,
        CodingProblem,
        AssessmentAttempt,
        CodeSubmission,
        ExecutionResult,
        PlagiarismFinding,
        ClientOrganization,
        ClientJobRequest,
        SharedCandidateRecord,
        ClientFeedback,
        HireConfidenceReport,
        HRInterview,
        HRFeedback,
        OfferTemplate,
        OfferLetter,
        OnboardingRecord,
        OnboardingDocument,
        RecruitmentCost,
        AIEvaluation,
        RetentionRunLog,
        CandidateDeletionRequest,
    ]
    first_counts = {model.__name__: model.objects.count() for model in min_10_models}
    first_non_seed_audit = AuditLog.objects.exclude(action="seed.tenant_initialized").count()
    for name, count in first_counts.items():
        assert count >= 10, f"Expected >= 10 showcase rows for {name}, got {count}"

    # Verify every key workflow status enum has demo coverage
    assert set(JobStatus.values).issubset(set(Job.objects.values_list("status", flat=True)))
    assert set(ApplicationStatus.values).issubset(
        set(Application.objects.values_list("status", flat=True))
    )
    assert set(OfferStatus.values).issubset(
        set(OfferLetter.objects.values_list("status", flat=True))
    )

    # Verify idempotency on second run (only append-only seed.tenant_initialized x2 repeats)
    call_command("seed_synthetic_data", "--showcase")
    second_counts = {model.__name__: model.objects.count() for model in min_10_models}
    for name in first_counts:
        if name == "AuditLog":
            non_seed = AuditLog.objects.exclude(action="seed.tenant_initialized").count()
            assert non_seed == first_non_seed_audit
        else:
            assert second_counts[name] == first_counts[name], f"{name} drifted on re-run"

    # Verify no unusable synthetic passkey rows block password login on seeded demo users
    assert PasskeyCredential.objects.filter(credential_id__startswith="synth-cred-").count() == 0

    demo_password = os.getenv("SYNTHETIC_DEMO_PASSWORD", "SynthDemo@2026!")
    client = APIClient()
    for url, payload in [
        (
            "/api/v1/auth/staff/login/",
            {"email": "admin@acme.example.test", "password": demo_password},
        ),
        (
            "/api/v1/auth/staff/login/",
            {"email": "recruiter@acme.example.test", "password": demo_password},
        ),
        (
            "/api/v1/auth/client/login/",
            {
                "company_slug": "acme-staffing-synth",
                "email": "client@acme.example.test",
                "password": demo_password,
            },
        ),
        (
            "/api/v1/auth/candidate/login/",
            {
                "company_slug": "acme-staffing-synth",
                "email": "candidate@acme.example.test",
                "password": demo_password,
                "consent_accepted": True,
            },
        ),
    ]:
        resp = client.post(url, payload, format="json")
        assert resp.status_code == 200, f"Login failed for {payload}: {resp.content}"
        body = resp.json()
        assert body["mfa_required"] is False
        assert body.get("access")
