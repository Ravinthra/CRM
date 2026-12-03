"""Protected HTTP job endpoints invoked by Supabase pg_cron + pg_net or Azure cron."""

from __future__ import annotations

import logging

from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.scheduler import (
    execute_scheduled_job,
    is_job_secret_configured,
    verify_job_secret,
)

logger = logging.getLogger(__name__)


class HasValidJobSecret(BasePermission):
    """Fail-closed constant-time X-CRM-Job-Secret check for automated cron endpoints."""

    message = "Valid X-CRM-Job-Secret header is required."

    def has_permission(self, request, view) -> bool:
        if not is_job_secret_configured():
            logger.warning("Rejected scheduled job call: CRM_JOB_SECRET is missing or weak.")
            return False
        provided = request.headers.get("X-CRM-Job-Secret", "")
        if not verify_job_secret(provided):
            logger.warning("Rejected scheduled job call with invalid X-CRM-Job-Secret.")
            return False
        return True


class BaseScheduledJobView(APIView):
    """Base POST-only endpoint enforcing job secret, tenant scope, and idempotency."""

    permission_classes = [HasValidJobSecret]
    authentication_classes = []
    http_method_names = ["post", "options"]
    job_name: str = ""

    def _run(self, request) -> Response:
        data = request.data if isinstance(request.data, dict) else {}
        company_id = (
            data.get("company_id")
            or request.query_params.get("company_id")
            or None
        )
        idempotency_key = (
            request.headers.get("X-Idempotency-Key")
            or data.get("idempotency_key")
            or ""
        )
        options = {
            "include_daily_digest": bool(data.get("include_daily_digest", False)),
            "grace_minutes": int(data.get("grace_minutes", 15)),
            "triggered_by": str(data.get("triggered_by", "http_cron"))[:64],
        }
        try:
            payload = execute_scheduled_job(
                job_name=self.job_name,
                idempotency_key=str(idempotency_key),
                company_id=str(company_id) if company_id else None,
                options=options,
            )
        except (ValueError, DjangoValidationError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except LookupError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        return Response(payload, status=status.HTTP_200_OK)


_JOB_PARAMS = [
    OpenApiParameter("company_id", OpenApiTypes.UUID, OpenApiParameter.QUERY, required=False),
]


class ScheduledScreeningJobView(BaseScheduledJobView):
    job_name = "screening"

    @extend_schema(
        tags=["Scheduler Jobs"],
        summary="Run AI screening sweep across pending applications (/jobs/screening)",
        parameters=_JOB_PARAMS,
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT, 403: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        return self._run(request)


class ScheduledRemindersJobView(BaseScheduledJobView):
    job_name = "reminders"

    @extend_schema(
        tags=["Scheduler Jobs"],
        summary="Run aptitude, interview, joining & daily digest reminders (/jobs/reminders)",
        parameters=_JOB_PARAMS,
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT, 403: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        return self._run(request)


class ScheduledNoShowJobView(BaseScheduledJobView):
    job_name = "no-show"

    @extend_schema(
        tags=["Scheduler Jobs"],
        summary="Run Round 1 overdue no-show evaluator (/jobs/no-show)",
        parameters=_JOB_PARAMS,
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT, 403: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        return self._run(request)


class ScheduledOfferExpiryJobView(BaseScheduledJobView):
    job_name = "offer-expiry"

    @extend_schema(
        tags=["Scheduler Jobs"],
        summary="Run offer Day-5 reminders and Day-7 expiry sweep (/jobs/offer-expiry)",
        parameters=_JOB_PARAMS,
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT, 403: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        return self._run(request)


class ScheduledRecordingCleanupJobView(BaseScheduledJobView):
    job_name = "recording-cleanup"

    @extend_schema(
        tags=["Scheduler Jobs"],
        summary="Run 90-day DPDP recording retention cleanup (/jobs/recording-cleanup)",
        parameters=_JOB_PARAMS,
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT, 403: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        return self._run(request)
