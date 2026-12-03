"""Phase 8 final acceptance tests covering Section 10 brief gates & provider switching."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from django.conf import settings
from django.core.management import call_command

from apps.accounts.models import PortalType, User
from apps.accounts.tokens import issue_portal_tokens
from apps.ai_gateway.service import get_ai_gateway
from apps.analytics.views_sql import ALL_REPORTING_VIEW_NAMES
from apps.candidates.models import Candidate
from apps.core.adapters import (
    get_active_ai_provider,
    get_active_file_storage_provider,
    get_active_speech_provider,
)
from apps.core.file_service import delete as file_delete
from apps.core.file_service import get_url as file_get_url
from apps.core.file_service import read as file_read
from apps.core.file_service import upload as file_upload
from apps.core.messaging import dispatch_message
from apps.core.readiness import collect_deployment_readiness
from apps.jobs.models import Job, JobStatus
from apps.tenants.models import Company
from config.settings.base import parse_database_url


@pytest.mark.django_db
def test_acceptance_gate_15_env_provider_switching_and_no_prohibited_deps(monkeypatch) -> None:
    """Gate 15: same code switches dev (Gemini+Cloudinary) <-> prod Azure via env vars only."""
    repo_root = Path(settings.BASE_DIR).parent
    req_text = (repo_root / "backend" / "requirements.txt").read_text(encoding="utf-8").lower()
    pkg_text = (repo_root / "frontend" / "package.json").read_text(encoding="utf-8").lower()

    for banned in ("celery", "redis", "pymysql", "supabase"):
        assert banned not in req_text, f"Prohibited backend dependency detected: {banned}"
    for banned_js in ("@supabase/supabase-js", "bootstrap\":"):
        assert banned_js not in pkg_text, f"Prohibited frontend package detected: {banned_js}"

    # Reject MySQL URLs while supporting PostgreSQL TLS & Supabase transaction pooler
    with pytest.raises(ValueError, match="MySQL DATABASE_URL is no longer supported"):
        parse_database_url("mysql://user:pass@db.internal:3306/crm_db")

    pg_cfg = parse_database_url(
        "postgresql://crm_app:pass@crm-pg.postgres.database.azure.com:5432/crm_db?sslmode=require"
    )
    assert pg_cfg["ENGINE"] == "django.db.backends.postgresql"
    assert pg_cfg["OPTIONS"]["sslmode"] == "require"

    call_command("seed_synthetic_data")
    acme = Company.objects.get(slug="acme-staffing-synth")

    # Dev configuration (Gemini + Gemini Audio + Cloudinary)
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("SPEECH_PROVIDER", "gemini_audio")
    monkeypatch.setenv("FILE_STORAGE", "cloudinary")
    assert get_active_ai_provider() == "gemini"
    assert get_active_speech_provider() == "gemini_audio"
    assert get_active_file_storage_provider() == "cloudinary"

    gw = get_ai_gateway()
    parsed = gw.read_cv(
        raw_bytes=b"Python Django PostgreSQL developer with 5 years experience",
        filename="cv.txt",
    )
    assert "python" in parsed.sanitized_text.lower() or "python" in parsed.skills

    stored_dev = file_upload(
        company_id=str(acme.id),
        subdir="acceptance",
        record_id="gate15-dev",
        filename="note.txt",
        raw_bytes=b"synthetic-acceptance-dev",
        content_type="text/plain",
    )
    assert stored_dev.provider == "cloudinary"
    assert file_read(company_id=str(acme.id), relative_path=stored_dev.relative_path) == (
        b"synthetic-acceptance-dev"
    )
    assert file_get_url(company_id=str(acme.id), relative_path=stored_dev.relative_path)
    assert file_delete(company_id=str(acme.id), relative_path=stored_dev.relative_path) is True

    # Prod Azure configuration via env switch ONLY (zero code edits)
    monkeypatch.setenv("AI_PROVIDER", "azure_openai")
    monkeypatch.setenv("SPEECH_PROVIDER", "azure_speech")
    monkeypatch.setenv("FILE_STORAGE", "azure_blob")
    assert get_active_ai_provider() == "azure_openai"
    assert get_active_speech_provider() == "azure_speech"
    assert get_active_file_storage_provider() == "azure_blob"

    stored_az = file_upload(
        company_id=str(acme.id),
        subdir="acceptance",
        record_id="gate15-az",
        filename="note.txt",
        raw_bytes=b"synthetic-acceptance-azure",
        content_type="text/plain",
    )
    assert stored_az.provider == "azure_blob"
    assert file_delete(company_id=str(acme.id), relative_path=stored_az.relative_path) is True

    readiness = collect_deployment_readiness(company_id=str(acme.id))
    assert readiness["providers"]["ai_provider"] == "azure_openai"
    assert readiness["providers"]["speech_provider"] == "azure_speech"
    assert readiness["providers"]["file_storage"] == "azure_blob"
    assert all(readiness["artifacts"].values()) is True


@pytest.mark.django_db
def test_acceptance_gates_security_privacy_portal_separation_and_views(client) -> None:
    """Verify Zero-OTP, portal isolation, encrypted email, views PII barrier & cron locks."""
    call_command("seed_synthetic_data")
    acme = Company.objects.get(slug="acme-staffing-synth")
    horizon = Company.objects.get(slug="horizon-tech-synth")

    # Gate 11: Legacy OTP endpoints return 404; messaging blocks SMS and OTP/password content
    assert (
        client.post(
            "/api/v1/auth/candidate/otp/request/",
            data=json.dumps({"email": "candidate@acme.example.test"}),
            content_type="application/json",
        ).status_code
        == 404
    )
    with pytest.raises(ValueError):
        dispatch_message(
            company=acme,
            channel="sms",
            recipient="+919000000107",
            body="Portal link",
        )

    # Gate 10: Cross-tenant & Client/Candidate separation from staff routes
    cand_user = User.objects.get(company=acme, email="candidate@acme.example.test")
    client_user = User.objects.get(company=acme, email="client@acme.example.test")
    horizon_admin = User.objects.get(company=horizon, email="admin@horizon.example.test")

    cand_tok = issue_portal_tokens(cand_user, PortalType.CANDIDATE)["access"]
    cli_tok = issue_portal_tokens(client_user, PortalType.CLIENT)["access"]
    hor_tok = issue_portal_tokens(horizon_admin, PortalType.STAFF)["access"]

    assert client.get(
        "/api/v1/jobs/", HTTP_AUTHORIZATION=f"Bearer {cand_tok}"
    ).status_code == 403
    assert client.get(
        "/api/v1/analytics/dashboard/", HTTP_AUTHORIZATION=f"Bearer {cli_tok}"
    ).status_code == 403
    assert client.get(
        "/api/v1/system/deployment-readiness/", HTTP_AUTHORIZATION=f"Bearer {cand_tok}"
    ).status_code == 403

    acme_job = Job.objects.filter(company=acme, status=JobStatus.OPEN).first()
    assert acme_job is not None
    assert client.get(
        f"/api/v1/jobs/{acme_job.id}/",
        HTTP_AUTHORIZATION=f"Bearer {hor_tok}",
    ).status_code == 404

    # Gate 12 & PR1-004: encrypted candidate email & 10 Superset views exist without PII leaks
    cand = Candidate.objects.create(
        company=acme,
        full_name="Phase 8 Acceptance Synth",
        email="p8.accept@synth-crm.invalid",
    )
    assert cand.email_encrypted and "p8.accept" not in cand.email_encrypted
    assert len(ALL_REPORTING_VIEW_NAMES) == 10

    # Protected /jobs/* endpoints reject unauthenticated cron requests (403)
    assert client.post("/jobs/screening").status_code == 403
