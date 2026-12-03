"""Phase 11 Staging Settings, /jobs/* Cron Endpoints, Readiness Checks & Marketplace tests."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import subprocess
import sys
from io import StringIO
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from django.conf import settings
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.accounts.models import PortalType, User
from apps.analytics.jobs import send_daily_management_summary
from apps.aptitude.jobs import expire_overdue_attempts
from apps.core.scheduler import SCHEDULED_JOB_PATHS
from apps.interviews.jobs import check_interview_no_shows
from apps.rbac.services import seed_permissions_catalog
from apps.tenants.models import AuditLog, Company, MarketplaceWebhookEvent
from apps.tenants.services import create_company_with_defaults


@pytest.mark.django_db
def test_staging_and_prod_settings_enforce_security_invariants() -> None:
    backend_dir = str(Path(settings.BASE_DIR))
    valid_fernet = Fernet.generate_key().decode("utf-8")

    # Reject SQLite fallback + weak SECRET_KEY + legacy MySQL in staging
    bad_env = {
        **os.environ,
        "DATABASE_URL": "",
        "DJANGO_SETTINGS_MODULE": "config.settings.staging",
        "DJANGO_SECRET_KEY": "placeholder-too-short",
        "DB_ENGINE": "django.db.backends.sqlite3",
        "FIELD_ENCRYPTION_KEY": valid_fernet,
        "OTP_HASH_SECRET": "strong-otp-hmac-secret-123456",
        "DJANGO_ALLOWED_HOSTS": "staging.example.invalid",
        "CORS_ALLOWED_ORIGINS": "https://staging.example.invalid",
    }
    bad_proc = subprocess.run(
        [sys.executable, "-c", "import django; django.setup()"],
        cwd=backend_dir,
        env=bad_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert bad_proc.returncode != 0
    assert "ImproperlyConfigured" in bad_proc.stderr

    # Reject legacy MySQL engine in staging (PostgreSQL is mandatory in Phase 3+)
    bad_mysql_env = {
        **os.environ,
        "DATABASE_URL": "",
        "DJANGO_SETTINGS_MODULE": "config.settings.staging",
        "DJANGO_SECRET_KEY": "s3cr3t-k3y-v4lid-random-long-string-for-staging-testing-112233",
        "DB_ENGINE": "django.db.backends.mysql",
        "FIELD_ENCRYPTION_KEY": valid_fernet,
        "OTP_HASH_SECRET": "otp-hmac-secret-strong-value-001122",
        "CRM_JOB_SECRET": "cron-job-secret-strong-random-value-min-32-chars",
        "DJANGO_ALLOWED_HOSTS": "staging.synth-crm.invalid",
        "CORS_ALLOWED_ORIGINS": "https://staging.synth-crm.invalid",
    }
    bad_mysql_proc = subprocess.run(
        [sys.executable, "-c", "import django; django.setup()"],
        cwd=backend_dir,
        env=bad_mysql_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert bad_mysql_proc.returncode != 0
    assert "PostgreSQL" in bad_mysql_proc.stderr

    # Reject localhost CORS origin in prod settings
    bad_prod_env = {
        **os.environ,
        "DATABASE_URL": "",
        "DJANGO_SETTINGS_MODULE": "config.settings.prod",
        "DJANGO_SECRET_KEY": "s3cr3t-k3y-v4lid-random-long-string-for-prod-testing-998877",
        "DB_ENGINE": "django.db.backends.postgresql",
        "FIELD_ENCRYPTION_KEY": valid_fernet,
        "OTP_HASH_SECRET": "otp-hmac-secret-strong-value-001122",
        "CRM_JOB_SECRET": "cron-job-secret-strong-random-value-min-32-chars",
        "DJANGO_ALLOWED_HOSTS": "app.synth-crm.invalid",
        "CORS_ALLOWED_ORIGINS": "http://localhost:5173",
    }
    bad_prod_proc = subprocess.run(
        [sys.executable, "-c", "import django; django.setup()"],
        cwd=backend_dir,
        env=bad_prod_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert bad_prod_proc.returncode != 0
    assert "localhost" in bad_prod_proc.stderr

    # Reject weak/missing CRM_JOB_SECRET in staging
    bad_job_env = {
        **os.environ,
        "DATABASE_URL": "",
        "DJANGO_SETTINGS_MODULE": "config.settings.staging",
        "DJANGO_SECRET_KEY": "s3cr3t-k3y-v4lid-random-long-string-for-staging-testing-112233",
        "DB_ENGINE": "django.db.backends.postgresql",
        "DB_HOST": "postgres.internal.synth-crm.invalid",
        "DB_PORT": "5432",
        "FIELD_ENCRYPTION_KEY": valid_fernet,
        "OTP_HASH_SECRET": "otp-hmac-secret-strong-value-001122",
        "CRM_JOB_SECRET": "weak-short-job-secret",
        "DJANGO_ALLOWED_HOSTS": "staging.synth-crm.invalid",
        "CORS_ALLOWED_ORIGINS": "https://staging.synth-crm.invalid",
    }
    bad_job_proc = subprocess.run(
        [sys.executable, "-c", "import django; django.setup()"],
        cwd=backend_dir,
        env=bad_job_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert bad_job_proc.returncode != 0
    assert "CRM_JOB_SECRET" in bad_job_proc.stderr

    # Accept hardened staging settings cleanly with PostgreSQL
    good_env = {
        **os.environ,
        "DATABASE_URL": "",
        "DJANGO_SETTINGS_MODULE": "config.settings.staging",
        "DJANGO_SECRET_KEY": "s3cr3t-k3y-v4lid-random-long-string-for-staging-testing-112233",
        "DB_ENGINE": "django.db.backends.postgresql",
        "DB_HOST": "postgres.internal.synth-crm.invalid",
        "DB_PORT": "5432",
        "FIELD_ENCRYPTION_KEY": valid_fernet,
        "OTP_HASH_SECRET": "otp-hmac-secret-strong-value-001122",
        "CRM_JOB_SECRET": "cron-job-secret-strong-random-value-min-32-chars",
        "DJANGO_ALLOWED_HOSTS": "staging.synth-crm.invalid",
        "CORS_ALLOWED_ORIGINS": "https://staging.synth-crm.invalid",
    }
    good_proc = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import django, json; django.setup(); "
                "from django.conf import settings; "
                "print(json.dumps({"
                "'debug': settings.DEBUG, "
                "'fallback': settings.DB_FALLBACK_ACTIVE, "
                "'ssl': settings.SESSION_COOKIE_SECURE, "
                "'hsts': settings.SECURE_HSTS_SECONDS"
                "}))"
            ),
        ],
        cwd=backend_dir,
        env=good_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert good_proc.returncode == 0, good_proc.stderr
    parsed = json.loads(good_proc.stdout.strip().splitlines()[-1])
    assert parsed == {"debug": False, "fallback": False, "ssl": True, "hsts": 31536000}


@pytest.mark.django_db
def test_scheduled_job_runners_and_tenant_safety() -> None:
    assert len(SCHEDULED_JOB_PATHS) == 5

    seed_permissions_catalog()
    company, _ = create_company_with_defaults(
        name="Phase 11 Scheduler Co", slug="p11-scheduler-co"
    )
    exp_res = expire_overdue_attempts()
    assert exp_res["companies_processed"] >= 1
    ns_res = check_interview_no_shows()
    assert ns_res["companies_processed"] >= 1
    digest_res = send_daily_management_summary(company_id=str(company.id))
    assert digest_res["company_id"] == str(company.id)


@pytest.mark.django_db
def test_deployment_readiness_endpoint_rbac_and_artifacts() -> None:
    api_client = APIClient()
    seed_permissions_catalog()
    company, roles = create_company_with_defaults(name="Phase 11 Co", slug="p11-co")

    admin_user = User.objects.create_user(
        email="p11.admin@example.test",
        full_name="P11 Admin",
        password="StrongPassword!2026",
        company=company,
        portal_type=PortalType.STAFF,
    )
    recruiter_user = User.objects.create_user(
        email="p11.rec@example.test",
        full_name="P11 Recruiter",
        password="StrongPassword!2026",
        company=company,
        portal_type=PortalType.STAFF,
    )
    client_user = User.objects.create_user(
        email="p11.client@example.test",
        full_name="P11 Client",
        password=None,
        company=company,
        portal_type=PortalType.CLIENT,
    )
    super_admin = User.objects.create_user(
        email="p11.super@example.test",
        full_name="P11 Super Admin",
        password="StrongPassword!2026",
        company=None,
        portal_type=PortalType.SUPER_ADMIN,
        is_staff=True,
        is_superuser=True,
    )

    from apps.tenants.serializers import assign_user_roles

    assign_user_roles(admin_user, [roles["Admin"]], None)
    assign_user_roles(recruiter_user, [roles["Recruiter"]], None)

    assert api_client.get("/api/v1/system/deployment-readiness/").status_code == 401

    api_client.force_authenticate(user=recruiter_user)
    assert api_client.get("/api/v1/system/deployment-readiness/").status_code == 403

    api_client.force_authenticate(user=client_user)
    assert api_client.get("/api/v1/system/deployment-readiness/").status_code == 403

    api_client.force_authenticate(user=admin_user)
    admin_res = api_client.get("/api/v1/system/deployment-readiness/")
    assert admin_res.status_code == 200
    payload = admin_res.json()
    assert payload["company_id"] == str(company.id)
    assert payload["pending_migrations_count"] == 0
    assert all(payload["artifacts"].values()) is True
    assert settings.SECRET_KEY not in json.dumps(payload)
    if payload["database_vendor"] in {"postgresql", "mysql"}:
        from apps.analytics.views_sql import ALL_REPORTING_VIEW_NAMES

        assert len(payload["reporting_views_present"]) == len(ALL_REPORTING_VIEW_NAMES)
        assert len(payload["mysql_reporting_views_present"]) == len(ALL_REPORTING_VIEW_NAMES)

    api_client.force_authenticate(user=super_admin)
    sa_res = api_client.get("/api/v1/system/deployment-readiness/")
    assert sa_res.status_code == 200
    assert sa_res.json()["portal_scope"] == "super_admin"

    out = StringIO()
    call_command("verify_staging_readiness", json=True, stdout=out)
    cli_json = json.loads(out.getvalue())
    assert cli_json["artifacts"]["azure_staging_bicep"] is True
    assert cli_json["artifacts"]["azure_prod_compose"] is True
    assert cli_json["artifacts"]["azure_nginx_conf"] is True
    assert cli_json["artifacts"]["deployment_azure_doc"] is True


@pytest.mark.django_db
def test_marketplace_webhook_and_superadmin_event_inspection() -> None:
    api_client = APIClient()
    seed_permissions_catalog()
    company, roles = create_company_with_defaults(
        name="Phase 11 Market Co",
        slug="p11-market-co",
        marketplace_subscription_id="sub-p11-001",
    )
    admin_user = User.objects.create_user(
        email="p11.mkt.admin@example.test",
        full_name="P11 Market Admin",
        password="StrongPassword!2026",
        company=company,
        portal_type=PortalType.STAFF,
    )
    super_admin = User.objects.create_user(
        email="p11.mkt.super@example.test",
        full_name="P11 Market Super",
        password="StrongPassword!2026",
        company=None,
        portal_type=PortalType.SUPER_ADMIN,
        is_staff=True,
        is_superuser=True,
    )

    from apps.tenants.serializers import assign_user_roles

    assign_user_roles(admin_user, [roles["Admin"]], None)

    subscribe_body = json.dumps(
        {
            "delivery_id": "del-p11-001",
            "event_type": "Suspend",
            "subscription_id": "sub-p11-001",
            "plan_id": "enterprise",
        }
    ).encode("utf-8")

    # Bad signature rejected 401
    bad_resp = api_client.post(
        "/api/v1/webhooks/marketplace/",
        data=subscribe_body,
        content_type="application/json",
        HTTP_X_MARKETPLACE_SIGNATURE="sha256=invalid",
    )
    assert bad_resp.status_code == 401
    assert AuditLog.objects.filter(
        action="marketplace.signature_rejected", target_id="del-p11-001"
    ).exists()

    # Valid signature processes idempotently
    sig = hmac.new(
        b"test-marketplace-webhook-secret", subscribe_body, hashlib.sha256
    ).hexdigest()
    ok_resp = api_client.post(
        "/api/v1/webhooks/marketplace/",
        data=subscribe_body,
        content_type="application/json",
        HTTP_X_MARKETPLACE_SIGNATURE=f"sha256={sig}",
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["status"] == "processed"
    company.refresh_from_db()
    assert company.subscription_status == Company.SubscriptionStatus.SUSPENDED

    replay_resp = api_client.post(
        "/api/v1/webhooks/marketplace/",
        data=subscribe_body,
        content_type="application/json",
        HTTP_X_MARKETPLACE_SIGNATURE=f"sha256={sig}",
    )
    assert replay_resp.status_code == 200
    assert replay_resp.json()["status"] == "ignored_duplicate"
    assert MarketplaceWebhookEvent.objects.filter(delivery_id="del-p11-001").count() == 1

    # Tenant Admin cannot inspect global Super Admin marketplace webhook log
    api_client.force_authenticate(user=admin_user)
    assert api_client.get("/api/v1/superadmin/marketplace-events/").status_code == 403

    # Super Admin can inspect webhook audit trail but stays blocked from candidate PII routes
    api_client.force_authenticate(user=super_admin)
    sa_events = api_client.get("/api/v1/superadmin/marketplace-events/")
    assert sa_events.status_code == 200
    body = sa_events.json()
    assert body["adapter_status"]["effective_mode"] == "mock"
    assert any(ev["delivery_id"] == "del-p11-001" for ev in body["events"])
    assert api_client.get("/api/v1/candidates/").status_code == 403
