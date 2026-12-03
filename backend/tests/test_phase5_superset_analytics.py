"""Phase 5 Apache Superset Analytics, Anonymized PostgreSQL Views & Dual-Tenant RLS Tests."""

from __future__ import annotations

import ast
import importlib.util
import json
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from django.core.management import call_command
from django.db import connection, transaction
from django.db.utils import ProgrammingError
from django.utils import timezone

from apps.accounts.models import PortalType, User
from apps.ai_gateway.models import AIEvaluation
from apps.analytics.models import CostCategory, RecruitmentCost
from apps.analytics.superset import build_superset_embed_payload
from apps.analytics.views_sql import ALL_REPORTING_VIEW_NAMES
from apps.aptitude.models import (
    AptitudeTest,
    AttemptStatus,
    IntegrityReviewStatus,
    TestAttempt,
)
from apps.assessments.models import AssessmentAttempt, RoleAssessment
from apps.assessments.models import AttemptStatus as R2AttemptStatus
from apps.candidates.models import ScreeningOutcome, ScreeningResult
from apps.core.adapters import SupersetAdapter
from apps.hiring.models import (
    ClientOrganization,
    ClientUser,
    HireConfidenceReport,
    HRInterview,
    SharedCandidateRecord,
)
from apps.interviews.models import (
    Interview,
    InterviewScorecard,
    InterviewStatus,
)
from apps.jobs.models import ApplicationStatus, Job, JobStatus
from apps.jobs.services import submit_application
from apps.offers.models import OfferLetter, OfferStatus, OnboardingRecord
from apps.rbac.services import seed_permissions_catalog
from apps.tenants.models import Company
from apps.tenants.services import create_company_with_defaults


def _login_staff(client, email: str, password: str) -> dict:
    resp = client.post(
        "/api/v1/auth/staff/login/",
        data=json.dumps({"email": email, "password": password}),
        content_type="application/json",
    )
    assert resp.status_code == 200, resp.content
    return resp.json()


def _login_client(client, company_slug: str, email: str, password: str) -> dict:
    resp = client.post(
        "/api/v1/auth/client/login/",
        data=json.dumps({"company_slug": company_slug, "email": email, "password": password}),
        content_type="application/json",
    )
    assert resp.status_code == 200, resp.content
    return resp.json()


def _auth(token: str) -> dict[str, str]:
    return {"HTTP_AUTHORIZATION": f"Bearer {token}"}


@pytest.mark.django_db
def test_superset_adapter_honest_modes_ssrf_and_live_guest_token(monkeypatch) -> None:
    seed_permissions_catalog()
    company, roles = create_company_with_defaults(name="Superset Mode Co", slug="superset-mode-co")
    mgmt = User.objects.create_user(
        email="mgmt.superset@example.test",
        password="SynthPassword@2026!",
        full_name="Meera Management",
        company=company,
        portal_type=PortalType.STAFF,
    )
    from apps.tenants.serializers import assign_user_roles

    assign_user_roles(mgmt, [roles["Management"]], None)

    monkeypatch.setenv("SUPERSET_MODE", "live")
    monkeypatch.setenv("SUPERSET_URL", "http://127.0.0.1:8088")
    monkeypatch.setenv("SUPERSET_DASHBOARD_ID", "")
    monkeypatch.setenv("SUPERSET_GUEST_USERNAME", "replace-with-superset-service-username")
    monkeypatch.setenv("SUPERSET_GUEST_PASSWORD", "replace-with-superset-service-password")

    # Missing / placeholder credentials downgrade live -> mock honestly
    status = SupersetAdapter().get_status()
    assert status.configured_mode == "live"
    assert status.effective_mode == "mock"
    payload = build_superset_embed_payload(user=mgmt, scope="all")
    assert payload["mode"] == "mock"
    assert payload["guest_token"] is None
    assert payload["sql_lab_enabled"] is False
    assert payload["data_upload_enabled"] is False
    assert payload["refresh_interval_seconds"] == 300
    assert payload["read_only_db_role"] == "crm_report"
    assert set(payload["reporting_views"]) == set(ALL_REPORTING_VIEW_NAMES)

    # SSRF guard blocks metadata IP
    monkeypatch.setenv("SUPERSET_URL", "http://169.254.169.254/latest/meta-data")
    with pytest.raises(ValueError, match="restricted"):
        build_superset_embed_payload(user=mgmt, scope="all")

    # Placeholder host (.example.invalid) downgrades to mock; real host acquires live guest token
    monkeypatch.setenv("SUPERSET_URL", "https://bi.example.invalid")
    monkeypatch.setenv("SUPERSET_DASHBOARD_ID", "11111111-2222-3333-4444-555555555555")
    monkeypatch.setenv("SUPERSET_GUEST_USERNAME", "superset_svc_bi")
    monkeypatch.setenv("SUPERSET_GUEST_PASSWORD", "StrongSupersetServicePass#2026")
    assert SupersetAdapter().get_status().effective_mode == "mock"

    monkeypatch.setenv("SUPERSET_URL", "https://superset.internal.crm")

    def _resp(obj: dict) -> MagicMock:
        m = MagicMock()
        m.read.return_value = json.dumps(obj).encode()
        m.__enter__.return_value = m
        return m

    opener_mock = MagicMock()
    opener_mock.open.side_effect = [
        _resp({"access_token": "sup-jwt-123"}),
        _resp({"result": "sup-csrf-456"}),
        _resp({"token": "guest-jwt-789"}),
    ]
    with patch("urllib.request.build_opener", return_value=opener_mock):
        live_payload = build_superset_embed_payload(user=mgmt, scope="all")

    assert live_payload["mode"] == "live"
    assert live_payload["guest_token"] == "guest-jwt-789"
    assert live_payload["rls_clauses"] == [{"clause": f"company_id = '{company.id}'"}]
    guest_call = opener_mock.open.call_args_list[2][0][0]
    sent_body = json.loads(guest_call.data.decode("utf-8"))
    assert sent_body["resources"] == [
        {"type": "dashboard", "id": "11111111-2222-3333-4444-555555555555"}
    ]
    assert sent_body["rls"] == [{"clause": f"company_id = '{company.id}'"}]


@pytest.mark.django_db
def test_superset_embed_multi_tenant_multi_role_rls_and_spoof_rejection(client) -> None:
    call_command("seed_synthetic_data")
    pw = "SynthDemo@2026!"
    company_a = Company.objects.get(slug="acme-staffing-synth")
    company_b = Company.objects.get(slug="horizon-tech-synth")

    mgmt_a = _login_staff(client, "management@acme.example.test", pw)
    rec_a = _login_staff(client, "recruiter@acme.example.test", pw)
    admin_b = _login_staff(client, "admin@horizon.example.test", pw)
    client_a = _login_client(client, company_a.slug, "client@acme.example.test", pw)

    # Spoofed query params NEVER override server-derived company_id or RLS scope
    resp_mgmt_a = client.get(
        f"/api/v1/analytics/superset/?company_id={company_b.id}&scope=all&rls=1%3D1",
        **_auth(mgmt_a["access"]),
    )
    assert resp_mgmt_a.status_code == 200
    d_mgmt = resp_mgmt_a.json()
    assert d_mgmt["locked_filters"]["company_id"] == str(company_a.id)
    assert d_mgmt["locked_filters"]["scope"] == "all"
    assert d_mgmt["rls_clauses"] == [{"clause": f"company_id = '{company_a.id}'"}]
    assert d_mgmt["sql_lab_enabled"] is False
    assert d_mgmt["refresh_interval_seconds"] == 300

    # Recruiter scope="own" locks recruiter_id strictly to self
    rec_user_a = User.objects.get(company=company_a, email="recruiter@acme.example.test")
    resp_rec_a = client.get(
        f"/api/v1/analytics/superset/?recruiter_id={company_b.id}&company_id={company_b.id}",
        **_auth(rec_a["access"]),
    )
    assert resp_rec_a.status_code == 200
    d_rec = resp_rec_a.json()
    assert d_rec["locked_filters"]["company_id"] == str(company_a.id)
    assert d_rec["locked_filters"]["scope"] == "own"
    assert d_rec["locked_filters"]["recruiter_id"] == str(rec_user_a.id)

    # Second tenant sees strictly own company_id
    resp_b = client.get("/api/v1/analytics/superset/", **_auth(admin_b["access"]))
    assert resp_b.status_code == 200
    assert resp_b.json()["locked_filters"]["company_id"] == str(company_b.id)

    # Client blocked from staff Superset endpoint; allowed only on own portal Superset endpoint
    assert client.get("/api/v1/analytics/superset/", **_auth(client_a["access"])).status_code == 403
    resp_cli = client.get(
        f"/api/v1/client/analytics/superset/?company_id={company_b.id}",
        **_auth(client_a["access"]),
    )
    assert resp_cli.status_code == 200
    d_cli = resp_cli.json()
    client_org = ClientUser.objects.get(user__email="client@acme.example.test").client
    assert d_cli["locked_filters"]["company_id"] == str(company_a.id)
    assert d_cli["locked_filters"]["client_id"] == str(client_org.id)
    assert d_cli["locked_filters"]["agency_only"] is True
    assert {"clause": "is_agency_job = TRUE"} in d_cli["rls_clauses"]

    # Candidate blocked from both Superset endpoints
    reg = client.post(
        "/api/v1/auth/candidate/register/",
        data=json.dumps(
            {
                "company_slug": company_a.slug,
                "email": "p5.superset.cand@example.test",
                "full_name": "Candidate Five",
                "phone": "+919000055501",
                "password": pw,
                "consent_accepted": True,
            }
        ),
        content_type="application/json",
    )
    assert reg.status_code == 201
    h_cand = _auth(reg.json()["access"])
    assert client.get("/api/v1/analytics/superset/", **h_cand).status_code == 403
    assert client.get("/api/v1/client/analytics/superset/", **h_cand).status_code == 403


@pytest.mark.django_db
def test_dual_tenant_client_filter_reconciliation_and_postgresql_10_views(client) -> None:
    call_command("seed_synthetic_data")
    pw = "SynthDemo@2026!"
    company_a = Company.objects.get(slug="acme-staffing-synth")
    company_b = Company.objects.get(slug="horizon-tech-synth")

    hr_a = _login_staff(client, "hrmanager@acme.example.test", pw)
    mgmt_a = _login_staff(client, "management@acme.example.test", pw)
    admin_b = _login_staff(client, "admin@horizon.example.test", pw)
    h_hr_a = _auth(hr_a["access"])
    h_mgmt_a = _auth(mgmt_a["access"])
    h_admin_b = _auth(admin_b["access"])

    hr_user_a = User.objects.get(company=company_a, email="hrmanager@acme.example.test")
    rec_user_a = User.objects.get(company=company_a, email="recruiter@acme.example.test")
    int_user_a = User.objects.get(company=company_a, email="interviewer@acme.example.test")
    client_org_a = ClientOrganization.objects.filter(company=company_a).first()
    assert client_org_a is not None

    job_a = Job.objects.create(
        company=company_a,
        created_by=rec_user_a,
        approved_by=hr_user_a,
        title="Staff Data Architect Synth",
        slug="staff-data-architect-synth",
        department="Engineering",
        description="PostgreSQL and Superset analytics architecture.",
        skills_json=["PostgreSQL", "Python"],
        location="Bengaluru",
        is_agency_job=True,
        status=JobStatus.OPEN,
    )
    app_a = submit_application(
        job=job_a,
        full_name="Neha Phase5 Synth",
        email="neha.p5@example.test",
        phone="+919000055510",
        source_code="linkedin_feed",
        consent_accepted=True,
    )
    app_a.status = ApplicationStatus.JOINED
    app_a.save(update_fields=["status", "updated_at"])

    ScreeningResult.objects.create(
        company=company_a,
        job=job_a,
        application=app_a,
        candidate=app_a.candidate,
        model_version="gemini-2.5-flash",
        match_score=91.5,
        reason_summary="Strong match",
        recommended_outcome=ScreeningOutcome.SHORTLISTED,
        final_outcome=ScreeningOutcome.SHORTLISTED,
    )
    apt_a = AptitudeTest.objects.filter(company=company_a).first()
    TestAttempt.objects.create(
        company=company_a,
        test=apt_a,
        application=app_a,
        candidate=app_a.candidate,
        invite_token="p5-apt-tok",
        invite_expires_at=timezone.now() + timedelta(days=2),
        status=AttemptStatus.SUBMITTED,
        score_percentage=86.0,
        integrity_score=100.0,
        is_flagged=True,
        integrity_review_status=IntegrityReviewStatus.PENDING_REVIEW,
        passed=True,
    )
    iv_a = Interview.objects.create(
        company=company_a,
        application=app_a,
        job=job_a,
        candidate=app_a.candidate,
        scheduled_by=rec_user_a,
        interviewer=int_user_a,
        round_number=1,
        title="Round 1 Technical",
        status=InterviewStatus.COMPLETED,
        scheduled_start_at=timezone.now(),
        scheduled_end_at=timezone.now() + timedelta(minutes=30),
        passed=True,
    )
    InterviewScorecard.objects.create(
        company=company_a,
        interview=iv_a,
        technical_score=85.0,
        problem_solving_score=82.0,
        practical_score=80.0,
        communication_score=88.0,
        confidence_score=84.0,
        weighted_total_score=83.6,
        passed=True,
        summary_reason="Solid technical architecture.",
    )
    assm_a = RoleAssessment.objects.create(
        company=company_a,
        created_by=rec_user_a,
        job=job_a,
        title="Data SQL Coding Round",
        role_track="data_analytics",
    )
    AssessmentAttempt.objects.create(
        company=company_a,
        application=app_a,
        candidate=app_a.candidate,
        job=job_a,
        assessment=assm_a,
        invited_by=rec_user_a,
        status=R2AttemptStatus.PASSED,
        total_score=88.0,
        passed=True,
    )
    SharedCandidateRecord.objects.create(
        company=company_a,
        application=app_a,
        candidate=app_a.candidate,
        job=job_a,
        client=client_org_a,
        shared_by=rec_user_a,
        status=SharedCandidateRecord.ShareStatus.APPROVED,
    )
    HireConfidenceReport.objects.create(
        company=company_a,
        application=app_a,
        candidate=app_a.candidate,
        generated_by=rec_user_a,
        confidence_score=89.0,
        recommendation="strong_hire",
        summary="Consistent high performance across all rounds.",
        model_version="gemini-2.5-flash",
    )
    HRInterview.objects.create(
        company=company_a,
        application=app_a,
        candidate=app_a.candidate,
        job=job_a,
        hr_reviewer=hr_user_a,
        scheduled_by=hr_user_a,
        scheduled_start_at=timezone.now(),
    )
    off_a = OfferLetter.objects.create(
        company=company_a,
        application=app_a,
        candidate=app_a.candidate,
        job=job_a,
        created_by=hr_user_a,
        approved_by=hr_user_a,
        status=OfferStatus.ACCEPTED,
        designation="Staff Data Architect",
        work_location="Bengaluru",
        joining_date=timezone.localdate(),
        annual_ctc_inr=2400000,
        terms_and_conditions="Standard terms.",
        approved_at=timezone.now(),
        sent_at=timezone.now() - timedelta(days=1),
        accepted_at=timezone.now(),
    )
    OnboardingRecord.objects.create(
        company=company_a,
        application=app_a,
        candidate=app_a.candidate,
        offer=off_a,
        expected_joining_date=timezone.localdate(),
        joining_status=OnboardingRecord.JoiningStatus.JOINED,
        joined_at=app_a.created_at + timedelta(days=10),
        confirmed_by=hr_user_a,
    )
    RecruitmentCost.objects.create(
        company=company_a,
        job=job_a,
        source_code="linkedin_feed",
        category=CostCategory.JOB_BOARD,
        description="LinkedIn Campaign Q4",
        amount_inr=18500,
        recorded_by=hr_user_a,
    )
    AIEvaluation.objects.create(
        company=company_a,
        module="screening",
        operation="match",
        target_type="Application",
        target_id=str(app_a.id),
        model_version="gemini-2.5-flash",
        estimated_cost_inr=Decimal("42.2500"),
    )

    # Management sees client/job/recruiter/source filter_options & clean malformed UUID resilience
    dash_mgmt = client.get("/api/v1/analytics/dashboard/", **h_mgmt_a)
    assert dash_mgmt.status_code == 200
    d_json = dash_mgmt.json()
    assert any(c["id"] == str(client_org_a.id) for c in d_json["filter_options"]["clients"])
    assert any(j["id"] == str(job_a.id) for j in d_json["filter_options"]["jobs"])

    bad_uuid_dash = client.get(
        "/api/v1/analytics/dashboard/?client_id=not-a-uuid&job_id=bad",
        **h_mgmt_a,
    )
    assert bad_uuid_dash.status_code == 200

    # Client filter narrows cleanly to shared/agency job records
    cli_filtered = client.get(
        f"/api/v1/analytics/dashboard/?client_id={client_org_a.id}",
        **h_mgmt_a,
    )
    assert cli_filtered.status_code == 200
    assert cli_filtered.json()["kpis"]["total_applications"] == 1
    assert cli_filtered.json()["joinings"]["joined"] == 1

    # Company B must remain completely isolated (0 jobs/apps/costs from Company A)
    dash_b = client.get("/api/v1/analytics/dashboard/", **h_admin_b).json()
    assert not any(c["id"] == str(client_org_a.id) for c in dash_b["filter_options"]["clients"])
    assert not any(j["id"] == str(job_a.id) for j in dash_b["filter_options"]["jobs"])
    assert dash_b["kpis"]["total_applications"] == 0

    # Reconciliation & Excel/PDF exports
    rec_a = client.get("/api/v1/analytics/reconcile/", **h_hr_a).json()
    assert rec_a["is_reconciled"] is True
    pdf_b = client.get("/api/v1/analytics/export/?export_format=pdf", **h_admin_b)
    assert pdf_b.status_code == 200 and pdf_b.content.startswith(b"%PDF-")

    if connection.vendor == "postgresql":
        reconciled_metrics = {c["metric"] for c in rec_a["checks"]}
        assert {
            "sql_view_v_report_job_funnel_apps",
            "sql_view_v_report_offers_sent",
            "sql_view_v_report_offers_accepted",
            "sql_view_v_report_offers_joined",
            "sql_view_v_report_round_scores_pending_integrity",
            "sql_view_v_report_cost_per_hire_ledger",
        }.issubset(reconciled_metrics)

        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT table_name FROM information_schema.views "
                "WHERE table_schema = current_schema()"
            )
            views = {str(r[0]) for r in cursor.fetchall()}
            assert set(ALL_REPORTING_VIEW_NAMES).issubset(views)

            # Assert ZERO PII, salary, or private asset columns exist across ALL 10 reporting views
            forbidden_cols = {
                "email",
                "email_encrypted",
                "email_hmac",
                "email_masked",
                "phone_encrypted",
                "phone_hmac",
                "phone_last4",
                "annual_ctc_inr",
                "ctc_breakup_encrypted",
                "sensitive_metadata_encrypted",
                "file_path",
                "meeting_link",
                "contact_email",
                "description",
            }
            for view_name in ALL_REPORTING_VIEW_NAMES:
                cursor.execute(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema() AND table_name = %s",
                    [view_name],
                )
                cols = {str(r[0]) for r in cursor.fetchall()}
                assert cols.isdisjoint(forbidden_cols), f"{view_name} exposed forbidden col: {cols}"

            from psycopg import sql

            # Check cross-company isolation across all 10 reporting views
            app_activity_views = {
                "v_report_pipeline_daily",
                "v_report_round_scores",
                "v_report_offers_joinings_kpi",
                "v_report_ai_spend_daily",
                "v_report_client_agency_summary",
                "v_report_interviews_schedule",
            }
            for view_name in app_activity_views:
                q_cnt = sql.SQL("SELECT COUNT(*) FROM public.{} WHERE company_id = %s").format(
                    sql.Identifier(view_name)
                )
                cursor.execute(q_cnt, [company_b.id])
                assert int(cursor.fetchone()[0]) == 0, f"{view_name} leaked into company_b!"

            # Cost & job funnel views contain horizon-tech-synth's own seeded baseline rows only
            cursor.execute(
                "SELECT COUNT(*) FROM v_report_job_funnel WHERE company_id = %s AND job_id = %s",
                [company_b.id, job_a.id],
            )
            assert int(cursor.fetchone()[0]) == 0

            expected_b_cost = sum(
                int(c.amount_inr) for c in RecruitmentCost.objects.filter(company=company_b)
            )
            cursor.execute(
                "SELECT COALESCE(SUM(ledger_cost_inr), 0) "
                "FROM v_report_cost_per_hire WHERE company_id = %s",
                [company_b.id],
            )
            assert int(cursor.fetchone()[0]) == expected_b_cost

            cursor.execute(
                "SELECT avg_screening_score, avg_aptitude_score, avg_round1_score, "
                "avg_round2_score, avg_hire_confidence_score, pending_integrity_reviews "
                "FROM v_report_round_scores WHERE company_id = %s AND job_id = %s",
                [company_a.id, job_a.id],
            )
            rs_row = cursor.fetchone()
            assert rs_row is not None
            assert float(rs_row[0]) == pytest.approx(91.5, abs=0.05)
            assert float(rs_row[1]) == pytest.approx(86.0, abs=0.05)
            assert float(rs_row[2]) == pytest.approx(83.6, abs=0.05)
            assert float(rs_row[3]) == pytest.approx(88.0, abs=0.05)
            assert float(rs_row[4]) == pytest.approx(89.0, abs=0.05)
            assert int(rs_row[5]) == 1

            cursor.execute(
                "SELECT shared_count, approved_count FROM v_report_client_agency_summary "
                "WHERE company_id = %s AND client_id = %s",
                [company_a.id, client_org_a.id],
            )
            cli_row = cursor.fetchone()
            assert cli_row is not None and int(cli_row[0]) == 1 and int(cli_row[1]) == 1

            cursor.execute(
                "SELECT round_label, interviews_count, completed_count "
                "FROM v_report_interviews_schedule WHERE company_id = %s ORDER BY round_label",
                [company_a.id],
            )
            iv_rows = {str(r[0]): (int(r[1]), int(r[2])) for r in cursor.fetchall()}
            assert iv_rows["round_1"] == (1, 1)
            assert iv_rows["hr"][0] == 1

            # Verify least-privilege role enforcement inside rolled-back savepoint
            blocked_tables = (
                "candidates",
                "users",
                "offers",
                "onboarding_documents",
                "recruitment_costs",
                "clients",
            )
            try:
                with transaction.atomic():
                    cursor.execute("CREATE ROLE test_crm_report_probe NOLOGIN;")
                    cursor.execute(
                        "REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public "
                        "FROM test_crm_report_probe;"
                    )
                    cursor.execute("GRANT USAGE ON SCHEMA public TO test_crm_report_probe;")
                    for view_name in ALL_REPORTING_VIEW_NAMES:
                        q_grant = sql.SQL(
                            "GRANT SELECT ON public.{} TO test_crm_report_probe;"
                        ).format(sql.Identifier(view_name))
                        cursor.execute(q_grant)
                    cursor.execute("SET LOCAL ROLE test_crm_report_probe;")
                    for view_name in ALL_REPORTING_VIEW_NAMES:
                        q_sel = sql.SQL("SELECT COUNT(*) FROM public.{};").format(
                            sql.Identifier(view_name)
                        )
                        cursor.execute(q_sel)
                        cursor.fetchone()
                    for blocked_tbl in blocked_tables:
                        q_blk = sql.SQL("SELECT COUNT(*) FROM public.{};").format(
                            sql.Identifier(blocked_tbl)
                        )
                        with pytest.raises(ProgrammingError) as exc_info:
                            with transaction.atomic():
                                cursor.execute(q_blk)
                        cause = exc_info.value.__cause__
                        assert (
                            getattr(cause, "sqlstate", None) or getattr(cause, "pgcode", None)
                        ) == "42501"
                    cursor.execute("RESET ROLE;")
                    raise RuntimeError("cleanup_savepoint")
            except RuntimeError as exc:
                if str(exc) != "cleanup_savepoint":
                    raise


def test_superset_config_and_bootstrap_files_enforce_no_sqllab_and_5min_refresh() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    superset_cfg = repo_root / "infra" / "superset" / "superset_config.py"
    bootstrap_py = repo_root / "infra" / "superset" / "bootstrap_superset.py"
    init_users_sql = repo_root / "infra" / "postgres" / "init-users.sql.example"
    compose_yml = repo_root / "docker-compose.yml"

    assert superset_cfg.exists()
    assert bootstrap_py.exists()

    cfg_src = superset_cfg.read_text(encoding="utf-8")
    tree = ast.parse(cfg_src)
    assert tree is not None
    assert '"EMBEDDED_SUPERSET": True' in cfg_src
    assert '"CACHE_DEFAULT_TIMEOUT": 300' in cfg_src
    assert '"SimpleCache"' in cfg_src
    assert "RedisCache" not in cfg_src

    spec = importlib.util.spec_from_file_location("crm_superset_bootstrap", bootstrap_py)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert set(mod.VIEW_NAMES) == set(ALL_REPORTING_VIEW_NAMES)
    assert ("can_sqllab", "Superset") in mod.FORBIDDEN_ANALYST_PERMS
    assert ("menu_access", "SQL Lab") in mod.FORBIDDEN_ANALYST_PERMS
    assert ("can_upload_data", "Database") in mod.FORBIDDEN_ANALYST_PERMS

    init_text = init_users_sql.read_text(encoding="utf-8")
    for view_name in ALL_REPORTING_VIEW_NAMES:
        assert f"GRANT SELECT ON public.{view_name} TO crm_report;" in init_text

    compose_text = compose_yml.read_text(encoding="utf-8")
    assert "apache/superset:" in compose_text
    assert "8088:8088" in compose_text
