"""Phase 3 PostgreSQL / Supabase migration parity & least-privilege guard tests."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from django.conf import settings
from django.db import connection, transaction
from django.db.utils import ProgrammingError

from apps.accounts.models import PortalType, User
from apps.analytics.views_sql import (
    create_mysql_reporting_views,
    create_reporting_views,
    drop_reporting_views,
)
from apps.candidates.models import Candidate
from apps.jobs.models import Application, Job, JobStatus
from apps.jobs.services import submit_application
from apps.rbac.services import seed_permissions_catalog
from apps.tenants.services import create_company_with_defaults
from config.settings.base import parse_database_url


def test_parse_database_url_supabase_pooler_and_azure_tls(monkeypatch) -> None:
    monkeypatch.delenv("DB_CONN_MAX_AGE", raising=False)
    monkeypatch.delenv("DB_DISABLE_SERVER_SIDE_CURSORS", raising=False)
    monkeypatch.delenv("DB_TRANSACTION_POOLER", raising=False)

    # Supabase Transaction Pooler (port 6543 + pgbouncer=true + percent-encoded password)
    supa_url = (
        "postgresql://postgres.projref:p%40ss%231@aws-0-ap-south-1.pooler.supabase.com:6543"
        "/postgres?sslmode=require&pgbouncer=true"
    )
    supa_cfg = parse_database_url(supa_url)
    assert supa_cfg["ENGINE"] == "django.db.backends.postgresql"
    assert supa_cfg["HOST"] == "aws-0-ap-south-1.pooler.supabase.com"
    assert supa_cfg["PORT"] == "6543"
    assert supa_cfg["NAME"] == "postgres"
    assert supa_cfg["USER"] == "postgres.projref"
    assert supa_cfg["PASSWORD"] == "p@ss#1"
    assert supa_cfg["CONN_MAX_AGE"] == 0
    assert supa_cfg["CONN_HEALTH_CHECKS"] is True
    assert supa_cfg["DISABLE_SERVER_SIDE_CURSORS"] is True
    assert supa_cfg["OPTIONS"]["sslmode"] == "require"

    # Azure Database for PostgreSQL Flexible Server defaults to sslmode=require + CONN_MAX_AGE=60
    azure_cfg = parse_database_url(
        "postgres://crm_app:StrongPass@crm-prod-pg.postgres.database.azure.com:5432/crm_db",
        ssl_ca="/etc/ssl/certs/DigiCertGlobalRootCA.crt.pem",
    )
    assert azure_cfg["ENGINE"] == "django.db.backends.postgresql"
    assert azure_cfg["PORT"] == "5432"
    assert azure_cfg["CONN_MAX_AGE"] == 60
    assert "DISABLE_SERVER_SIDE_CURSORS" not in azure_cfg
    assert azure_cfg["OPTIONS"]["sslmode"] == "require"
    assert azure_cfg["OPTIONS"]["sslrootcert"] == "/etc/ssl/certs/DigiCertGlobalRootCA.crt.pem"

    # Legacy MySQL URLs fail loudly after Phase 4 decommission; unknown schemes also fail loudly
    with pytest.raises(ValueError, match="MySQL DATABASE_URL is no longer supported"):
        parse_database_url("mysql://crm_app:pw@127.0.0.1:3306/crm_db")

    with pytest.raises(ValueError, match="Unsupported DATABASE_URL scheme"):
        parse_database_url("mongodb://localhost:27017/crm_db")


def test_test_settings_postgres_overrides_legacy_env() -> None:
    backend_dir = str(Path(settings.BASE_DIR))
    env = {
        **os.environ,
        "DJANGO_SETTINGS_MODULE": "config.settings.test",
        "TEST_USE_POSTGRES": "true",
        "TEST_DATABASE_URL": "postgresql://crm_admin:testpw@127.0.0.1:5433/crm_db?sslmode=disable",
        "DB_ENGINE": "django.db.backends.mysql",
        "DB_PORT": "3307",
    }
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import django, json; django.setup(); "
                "from django.conf import settings; "
                "db = settings.DATABASES['default']; "
                "print(json.dumps({'engine': db['ENGINE'], 'port': db['PORT'], "
                "'fallback': settings.DB_FALLBACK_ACTIVE}))"
            ),
        ],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert '"engine": "django.db.backends.postgresql"' in proc.stdout
    assert '"port": "5433"' in proc.stdout
    assert '"fallback": false' in proc.stdout


def test_views_sql_handles_postgresql_insufficient_privilege() -> None:
    # Backward-compatible RunPython aliases remain bound cleanly
    assert create_mysql_reporting_views is create_reporting_views

    cursor = MagicMock()
    err_42501 = ProgrammingError("permission denied for schema public")
    cause = Exception("insufficient privilege")
    cause.pgcode = "42501"
    err_42501.__cause__ = cause
    cursor.execute.side_effect = err_42501

    schema_editor = MagicMock()
    schema_editor.connection.vendor = "postgresql"
    schema_editor.connection.cursor.return_value.__enter__.return_value = cursor

    # Least-privilege role (crm_app) skips CREATE/DROP VIEW safely instead of crashing
    create_reporting_views(None, schema_editor)
    drop_reporting_views(None, schema_editor)

    # Genuine SQL errors (non-42501) still raise
    err_other = ProgrammingError("syntax error at or near")
    other_cause = Exception("syntax")
    other_cause.pgcode = "42601"
    err_other.__cause__ = other_cause
    cursor.execute.side_effect = err_other
    with pytest.raises(ProgrammingError):
        create_reporting_views(None, schema_editor)


@pytest.mark.django_db
def test_postgres_multi_tenant_parity_views_locks_and_encrypted_lookup() -> None:
    seed_permissions_catalog()
    company_a, _ = create_company_with_defaults(
        name="PG Parity Alpha",
        slug="pg-parity-alpha",
    )
    company_b, _ = create_company_with_defaults(
        name="PG Parity Beta",
        slug="pg-parity-beta",
    )
    staff_a = User.objects.create_user(
        email="recruiter.pg.a@example.test",
        password="SynthPassword@2026!",
        full_name="Recruiter PG Alpha",
        company=company_a,
        portal_type=PortalType.STAFF,
    )
    staff_b = User.objects.create_user(
        email="recruiter.pg.b@example.test",
        password="SynthPassword@2026!",
        full_name="Recruiter PG Beta",
        company=company_b,
        portal_type=PortalType.STAFF,
    )

    job_a = Job.objects.create(
        company=company_a,
        created_by=staff_a,
        title="Backend PostgreSQL Engineer",
        slug="backend-postgresql-engineer",
        department="Engineering",
        description="Build Django + PostgreSQL services.",
        skills_json=["Python", "Django", "PostgreSQL"],
        location="Bengaluru",
        status=JobStatus.OPEN,
    )
    job_b = Job.objects.create(
        company=company_b,
        created_by=staff_b,
        title="Frontend Engineer",
        slug="frontend-engineer",
        department="Product",
        description="React + Tailwind frontend.",
        skills_json=["React", "TypeScript"],
        location="Chennai",
        status=JobStatus.OPEN,
    )

    # Same synthetic email across two tenants must stay isolated with distinct HMAC digests
    app_a = submit_application(
        job=job_a,
        full_name="Shared Synth",
        email="shared.synth@example.test",
        phone="+919000088101",
        consent_accepted=True,
    )
    app_b = submit_application(
        job=job_b,
        full_name="Shared Synth",
        email="shared.synth@example.test",
        phone="+919000088101",
        consent_accepted=True,
    )

    cand_a = Candidate.objects.get(id=app_a.candidate_id)
    cand_b = Candidate.objects.get(id=app_b.candidate_id)
    assert cand_a.email == "shared.synth@example.test"
    assert cand_b.email == "shared.synth@example.test"
    assert cand_a.email_hmac != cand_b.email_hmac
    assert Candidate.objects.filter(company=company_a, email_hmac=cand_b.email_hmac).count() == 0

    # Transaction + select_for_update + .iterator() parity
    with transaction.atomic():
        locked = Application.objects.select_for_update().get(id=app_a.id)
        assert locked.company_id == company_a.id
    iterated = list(Candidate.objects.filter(company=company_a).iterator(chunk_size=1))
    assert [c.id for c in iterated] == [cand_a.id]

    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_setting('server_version_num')::int")
            assert cursor.fetchone()[0] >= 150000

            cursor.execute(
                "SELECT table_name FROM information_schema.views "
                "WHERE table_schema = current_schema() ORDER BY table_name"
            )
            views = {row[0] for row in cursor.fetchall()}
            assert {
                "v_report_job_funnel",
                "v_report_source_quality",
                "v_report_recruiter_performance",
            }.issubset(views)

            cursor.execute(
                "SELECT total_applications FROM v_report_job_funnel "
                "WHERE company_id = %s AND job_id = %s",
                [company_a.id, job_a.id],
            )
            row = cursor.fetchone()
            assert row is not None and int(row[0]) == 1
