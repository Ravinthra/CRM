"""Health, readiness, and system diagnostic views (Phase 0)."""

from __future__ import annotations

from django.conf import settings
from django.db import connection
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.adapters import (
    get_active_ai_provider,
    get_active_file_storage_provider,
    get_active_speech_provider,
    get_integration_statuses,
)
from apps.core.ai_gateway import get_ai_gateway
from apps.core.readiness import IsTenantAdminOrSuperAdmin, collect_deployment_readiness
from apps.core.scheduler import SCHEDULED_JOB_PATHS, is_job_secret_configured
from apps.core.serializers import (
    DeploymentReadinessSerializer,
    HealthLiveSerializer,
    HealthReadySerializer,
)


def _probe_database() -> dict:
    engine = settings.DATABASES["default"]["ENGINE"]
    is_postgres = engine == "django.db.backends.postgresql"
    is_mysql = engine == "django.db.backends.mysql"
    vendor = (
        "postgresql"
        if is_postgres
        else ("mysql" if is_mysql else ("sqlite" if "sqlite" in engine else connection.vendor))
    )
    fallback_active = bool(getattr(settings, "DB_FALLBACK_ACTIVE", False))
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        return {
            "engine": engine,
            "vendor": vendor,
            "is_postgres": is_postgres,
            "is_mysql": is_mysql,
            "fallback_active": fallback_active,
            "reachable": True,
            "error": None,
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "engine": engine,
            "vendor": vendor,
            "is_postgres": is_postgres,
            "is_mysql": is_mysql,
            "fallback_active": fallback_active,
            "reachable": False,
            "error": str(exc),
        }


def _collect_system_status() -> dict:
    db_status = _probe_database()
    ai_health = get_ai_gateway().get_health()
    integrations = get_integration_statuses()

    db_primary_live = bool(db_status.get("is_postgres"))
    if not db_status["reachable"]:
        overall = "unavailable"
    elif db_primary_live and not db_status["fallback_active"]:
        overall = "ready"
    else:
        overall = "degraded"

    return {
        "status": overall,
        "phase": "phase-4",
        "timestamp": timezone.now(),
        "database": db_status,
        "scheduler": {
            "mode": "pg_cron_http",
            "job_secret_configured": is_job_secret_configured(),
            "scheduled_jobs": list(SCHEDULED_JOB_PATHS),
        },
        "providers": {
            "ai_provider": get_active_ai_provider(),
            "speech_provider": get_active_speech_provider(),
            "file_storage": get_active_file_storage_provider(),
        },
        "ai_gateway": {
            "effective_mode": ai_health.effective_mode,
            "shared_gateway_enforced": ai_health.shared_gateway_enforced,
            "protected_attributes_filtered": list(ai_health.protected_attributes_filtered),
        },
        "integrations": integrations,
    }


class HealthLiveView(APIView):
    """Liveness endpoint confirming the Django/DRF process is serving requests."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        tags=["System"],
        summary="Liveness check",
        responses={200: HealthLiveSerializer},
        auth=[],
    )
    def get(self, request):
        payload = {
            "status": "ok",
            "service": "recruitment-crm-api",
            "phase": "phase-0",
            "timestamp": timezone.now(),
        }
        return Response(payload, status=status.HTTP_200_OK)


class HealthReadyView(APIView):
    """Strict infrastructure readiness probe (503 unless live PostgreSQL responds)."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        tags=["System"],
        summary="Strict PostgreSQL readiness probe",
        responses={200: HealthReadySerializer, 503: HealthReadySerializer},
        auth=[],
    )
    def get(self, request):
        payload = _collect_system_status()
        http_status = (
            status.HTTP_200_OK
            if payload["status"] == "ready"
            else status.HTTP_503_SERVICE_UNAVAILABLE
        )
        return Response(payload, status=http_status)


class SystemDiagnosticsView(APIView):
    """Non-failing diagnostic endpoint for the Phase 0 System Readiness console."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        tags=["System"],
        summary="Phase 0 system & integration status diagnostics",
        responses={200: HealthReadySerializer},
        auth=[],
    )
    def get(self, request):
        payload = _collect_system_status()
        return Response(payload, status=status.HTTP_200_OK)


class DeploymentReadinessView(APIView):
    """Authenticated Phase 11 deployment, backup, reporting view & Marketplace readiness report."""

    permission_classes = [IsTenantAdminOrSuperAdmin]

    @extend_schema(
        tags=["System"],
        summary="Fetch staging/release readiness checks (Admin & Super Admin only)",
        responses={200: DeploymentReadinessSerializer},
    )
    def get(self, request):
        cid = str(request.user.company_id) if request.user.company_id else None
        payload = collect_deployment_readiness(company_id=cid)
        return Response(payload, status=status.HTTP_200_OK)
