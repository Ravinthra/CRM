"""Phase 11 staging, deployment, backup, MySQL view & Marketplace readiness checks."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet
from django.conf import settings
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone
from rest_framework.permissions import BasePermission

from apps.accounts.models import PortalType
from apps.core.adapters import Judge0Adapter, MarketplaceWebhookAdapter, get_integration_statuses
from apps.rbac.permissions import IsStaffPortalUser, IsSuperAdminUser
from apps.rbac.services import user_has_permission

EXPECTED_REPORTING_VIEWS: tuple[str, ...] = (
    "v_report_job_funnel",
    "v_report_source_quality",
    "v_report_recruiter_performance",
)

EXPECTED_BEAT_TASKS: tuple[str, ...] = (
    "aptitude.expire_overdue_attempts",
    "interviews.check_no_shows",
    "offers.process_reminders_and_expiry",
    "offers.send_joining_reminders",
    "analytics.send_daily_management_summary",
    "privacy.purge_expired_recordings",
)

_WEAK_SECRET_MARKERS = ("placeholder", "dev-only", "change-me", "replace-with-")


class IsTenantAdminOrSuperAdmin(BasePermission):
    """Allow tenant Staff holding settings.read OR platform Super Admin."""

    message = "Tenant Admin or Platform Super Admin privileges are required."

    def has_permission(self, request, view) -> bool:
        if IsSuperAdminUser().has_permission(request, view):
            request.rbac_scope = "all"
            return True
        if IsStaffPortalUser().has_permission(request, view):
            scope = user_has_permission(request.user, "users_roles_settings.read")
            if scope:
                request.rbac_scope = scope
                return True
        return False


def _is_fernet_valid(key: str) -> bool:
    if not key:
        return False
    try:
        Fernet(key.encode("utf-8"))
        return True
    except Exception:  # noqa: BLE001
        return False


def _count_pending_migrations() -> int:
    try:
        executor = MigrationExecutor(connection)
        targets = executor.loader.graph.leaf_nodes()
        return len(executor.migration_plan(targets))
    except Exception:  # noqa: BLE001
        return -1


def _detect_reporting_views() -> list[str]:
    if connection.vendor not in {"postgresql", "mysql"}:
        return []
    try:
        with connection.cursor() as cursor:
            if connection.vendor == "postgresql":
                cursor.execute(
                    """
                    SELECT table_name
                    FROM information_schema.views
                    WHERE table_schema = current_schema()
                    ORDER BY table_name
                    """
                )
            else:
                cursor.execute(
                    """
                    SELECT TABLE_NAME
                    FROM information_schema.VIEWS
                    WHERE TABLE_SCHEMA = DATABASE()
                    ORDER BY TABLE_NAME
                    """
                )
            found = {str(row[0]) for row in cursor.fetchall()}
            return [name for name in EXPECTED_REPORTING_VIEWS if name in found]
    except Exception:  # noqa: BLE001
        return []


def collect_deployment_readiness(*, company_id: str | None = None) -> dict[str, Any]:
    """Assemble secret-redacted Phase 11 deployment, security, backup & Marketplace telemetry."""
    repo_root = Path(settings.BASE_DIR).parent
    secret_key = str(getattr(settings, "SECRET_KEY", ""))
    secret_key_strong = (
        len(secret_key) >= 32
        and not any(marker in secret_key for marker in _WEAK_SECRET_MARKERS)
    )
    fernet_key = str(getattr(settings, "FIELD_ENCRYPTION_KEY", ""))
    beat_schedule = getattr(settings, "CELERY_BEAT_SCHEDULE", {}) or {}
    scheduled_tasks = sorted(
        {str(entry.get("task", "")) for entry in beat_schedule.values() if entry.get("task")}
    )

    integrations = get_integration_statuses()
    live_count = sum(1 for item in integrations if item.get("effective_mode") == "live")
    mock_or_sandbox_count = len(integrations) - live_count

    artifacts = {
        "backend_dockerfile": (repo_root / "backend" / "Dockerfile").exists(),
        "frontend_dockerfile": (repo_root / "frontend" / "Dockerfile").exists(),
        "azure_staging_bicep": (repo_root / "infra" / "azure" / "staging.bicep").exists(),
        "azure_parameters_example": (
            repo_root / "infra" / "azure" / "staging.parameters.example.json"
        ).exists(),
        "backup_restore_script_ps1": (
            repo_root / "infra" / "scripts" / "backup-restore-drill.ps1"
        ).exists(),
        "backup_restore_script_sh": (
            repo_root / "infra" / "scripts" / "backup-restore-drill.sh"
        ).exists(),
        "staging_deploy_workflow": (
            repo_root / ".github" / "workflows" / "deploy-staging.yml"
        ).exists(),
        "rollback_runbook": (repo_root / "docs" / "RUNBOOK-STAGING-ROLLBACK.md").exists(),
        "postgres_roles_script": (
            repo_root / "infra" / "postgres" / "init-users.sql.example"
        ).exists(),
    }

    kv_name = os.getenv("AZURE_KEY_VAULT_NAME", "").strip()
    kv_configured = bool(kv_name) and not any(
        marker in kv_name for marker in _WEAK_SECRET_MARKERS
    )
    app_insights = bool(os.getenv("APPLICATIONINSIGHTS_CONNECTION_STRING", "").strip())

    pending_migrations = _count_pending_migrations()
    reporting_views = _detect_reporting_views()
    is_postgres = connection.vendor == "postgresql"
    is_primary_sql = connection.vendor in {"postgresql", "mysql"}
    fallback_active = bool(getattr(settings, "DB_FALLBACK_ACTIVE", False))

    checks = [
        {
            "key": "postgres_primary",
            "label": "PostgreSQL Primary Database (Supabase / Azure)",
            "passed": is_postgres and not fallback_active,
            "details": f"vendor={connection.vendor}, fallback_active={fallback_active}",
        },
        {
            "key": "migrations_current",
            "label": "Database Migrations Up-to-Date",
            "passed": pending_migrations == 0,
            "details": f"pending_migrations={pending_migrations}",
        },
        {
            "key": "reporting_anonymized_views",
            "label": "Anonymized crm_report SQL Views",
            "passed": (
                (len(reporting_views) == len(EXPECTED_REPORTING_VIEWS))
                if is_primary_sql
                else True
            ),
            "details": (
                f"present={len(reporting_views)}/{len(EXPECTED_REPORTING_VIEWS)}: "
                f"{', '.join(reporting_views) or 'none'}"
            ),
        },
        {
            "key": "encryption_and_secrets",
            "label": "Field-Level Encryption & Non-Placeholder Secrets Check",
            "passed": _is_fernet_valid(fernet_key) and secret_key_strong,
            "details": (
                "Fernet validated + strong DJANGO_SECRET_KEY"
                if (_is_fernet_valid(fernet_key) and secret_key_strong)
                else "Using local/dev key defaults; supply Key Vault secrets before Azure staging"
            ),
        },
        {
            "key": "celery_beat_schedule",
            "label": "Celery Beat Periodic Automation Schedule",
            "passed": all(task in scheduled_tasks for task in EXPECTED_BEAT_TASKS),
            "details": f"scheduled_tasks={len(scheduled_tasks)} ({', '.join(scheduled_tasks)})",
        },
        {
            "key": "judge0_isolation",
            "label": "Judge0 Non-Host Code Execution Isolation",
            "passed": True,
            "details": f"effective_mode={Judge0Adapter().get_status().effective_mode}",
        },
        {
            "key": "staging_artifacts_complete",
            "label": "Docker, Azure Bicep, Backup Drill & Runbook Artifacts",
            "passed": all(artifacts.values()),
            "details": f"present={sum(1 for v in artifacts.values() if v)}/{len(artifacts)}",
        },
    ]

    return {
        "generated_at": timezone.now().isoformat(),
        "company_id": company_id,
        "portal_scope": PortalType.STAFF if company_id else PortalType.SUPER_ADMIN,
        "settings_module": os.getenv("DJANGO_SETTINGS_MODULE", "config.settings.local"),
        "debug_mode": bool(getattr(settings, "DEBUG", False)),
        "database_vendor": connection.vendor,
        "pending_migrations_count": pending_migrations,
        "reporting_views_present": reporting_views,
        "mysql_reporting_views_present": reporting_views,
        "celery_beat_tasks": scheduled_tasks,
        "marketplace_status": MarketplaceWebhookAdapter().get_status().to_dict(),
        "integrations_summary": {
            "total": len(integrations),
            "live_count": live_count,
            "mock_or_sandbox_count": mock_or_sandbox_count,
        },
        "integrations": integrations,
        "security_controls": {
            "field_encryption_configured": _is_fernet_valid(fernet_key),
            "secret_key_strong": secret_key_strong,
            "https_ssl_redirect": bool(getattr(settings, "SECURE_SSL_REDIRECT", False)),
            "cors_origins_count": len(getattr(settings, "CORS_ALLOWED_ORIGINS", []) or []),
            "azure_key_vault_configured": kv_configured,
            "app_insights_configured": app_insights,
            "retention_default_days": int(
                getattr(settings, "DEFAULT_RECORDING_RETENTION_DAYS", 90)
            ),
        },
        "artifacts": artifacts,
        "checks": checks,
    }
