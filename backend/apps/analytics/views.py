"""REST API views for Phase 10 Dashboards, SQL Reconciliation, Cost Ledger & Exports."""

from __future__ import annotations

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.analytics.jobs import send_daily_management_summary
from apps.analytics.models import RecruitmentCost
from apps.analytics.serializers import RecruitmentCostCreateSerializer, RecruitmentCostSerializer
from apps.analytics.services import (
    build_analytics_pdf_bytes,
    build_analytics_xlsx_bytes,
    compute_analytics_dashboard,
    parse_analytics_filters,
    reconcile_analytics_with_sql,
)
from apps.analytics.superset import build_superset_embed_payload
from apps.jobs.models import Job
from apps.rbac.permissions import (
    HasDynamicRBACPermission,
    IsClientPortalUser,
    IsStaffPortalUser,
)
from apps.rbac.services import user_has_permission
from apps.tenants.models import Company
from apps.tenants.services import record_audit_event


class HasAnyStaffPermission(BasePermission):
    """Evaluate ANY allowed permission code mapped for the HTTP method."""

    def has_permission(self, request, view) -> bool:
        if not IsStaffPortalUser().has_permission(request, view):
            return False
        options_map = getattr(view, "permission_options_map", {})
        for code in options_map.get(request.method, ()):
            scope = user_has_permission(request.user, code)
            if scope:
                request.rbac_scope = scope
                return True
        return False


_FILTER_PARAMS = [
    OpenApiParameter(name="date_from", type=str, required=False),
    OpenApiParameter(name="date_to", type=str, required=False),
    OpenApiParameter(name="job_id", type=str, required=False),
    OpenApiParameter(name="recruiter_id", type=str, required=False),
    OpenApiParameter(name="client_id", type=str, required=False),
    OpenApiParameter(name="source_code", type=str, required=False),
]


class AnalyticsDashboardView(APIView):
    """Live multi-stage hiring funnel, KPIs, round scores, Time-to-Hire & Cost-per-Hire."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "dashboards.read"

    @extend_schema(
        tags=["Analytics & Reports"],
        summary="Fetch live tenant/role-scoped analytics KPIs, funnel & breakdowns",
        parameters=_FILTER_PARAMS,
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        company = get_object_or_404(Company, id=request.user.company_id)
        filters = parse_analytics_filters(request.query_params)
        scope = getattr(request, "rbac_scope", "all")
        payload = compute_analytics_dashboard(
            company=company,
            filters=filters,
            scope=scope,
            actor_user=request.user,
        )
        return Response(payload, status=status.HTTP_200_OK)


class AnalyticsReconcileView(APIView):
    """Cross-verify analytics totals directly against raw SQL tables and reporting views."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "dashboards.read"

    @extend_schema(
        tags=["Analytics & Reports"],
        summary="Reconcile dashboard metrics against source SQL tables & reporting views",
        parameters=_FILTER_PARAMS,
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        company = get_object_or_404(Company, id=request.user.company_id)
        filters = parse_analytics_filters(request.query_params)
        scope = getattr(request, "rbac_scope", "all")
        res = reconcile_analytics_with_sql(
            company=company,
            filters=filters,
            scope=scope,
            actor_user=request.user,
        )
        return Response(res, status=status.HTTP_200_OK)


class AnalyticsExportView(APIView):
    """Export anonymized hiring analytics report to Excel (.xlsx) or PDF (.pdf)."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "dashboards.export"

    @extend_schema(
        tags=["Analytics & Reports"],
        summary="Download Excel (.xlsx) or PDF (.pdf) hiring analytics report",
        parameters=[
            *_FILTER_PARAMS,
            OpenApiParameter(
                name="export_format",
                type=str,
                required=False,
                description="xlsx or pdf (defaults to xlsx)",
            ),
        ],
        responses={200: {"type": "string", "format": "binary"}},
    )
    def get(self, request):
        company = get_object_or_404(Company, id=request.user.company_id)
        filters = parse_analytics_filters(request.query_params)
        scope = getattr(request, "rbac_scope", "all")
        export_format = (
            (request.query_params.get("export_format") or "xlsx").strip().lower()
        )
        if export_format not in {"xlsx", "pdf"}:
            return Response(
                {"detail": "export_format must be 'xlsx' or 'pdf'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        dashboard_data = compute_analytics_dashboard(
            company=company,
            filters=filters,
            scope=scope,
            actor_user=request.user,
        )
        record_audit_event(
            company=company,
            actor_user=request.user,
            action="analytics.exported",
            module="analytics",
            target_type="Company",
            target_id=str(company.id),
            metadata={"export_format": export_format, "scope": scope},
            request=request,
        )

        if export_format == "pdf":
            pdf_bytes, mode = build_analytics_pdf_bytes(
                company=company, dashboard_data=dashboard_data
            )
            resp = HttpResponse(pdf_bytes, content_type="application/pdf")
            resp["Content-Disposition"] = (
                f'attachment; filename="analytics-report-{company.slug}.pdf"'
            )
            resp["X-PDF-Render-Mode"] = mode
            return resp

        xlsx_bytes = build_analytics_xlsx_bytes(company=company, dashboard_data=dashboard_data)
        resp = HttpResponse(
            xlsx_bytes,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = (
            f'attachment; filename="analytics-report-{company.slug}.xlsx"'
        )
        return resp


class RecruitmentCostListCreateView(APIView):
    """List or record hiring expense items for transparent Cost-per-Hire tracking."""

    permission_classes = [HasAnyStaffPermission]
    permission_options_map = {
        "GET": ("dashboards.read",),
        "POST": ("users_roles_settings.update", "offers.create"),
    }

    @extend_schema(
        tags=["Analytics & Reports"],
        summary="List company recruitment cost entries",
        responses={200: RecruitmentCostSerializer(many=True)},
    )
    def get(self, request):
        costs = RecruitmentCost.objects.filter(
            company_id=request.user.company_id
        ).select_related("job", "recorded_by")
        return Response(RecruitmentCostSerializer(costs, many=True).data, status=200)

    @extend_schema(
        tags=["Analytics & Reports"],
        summary="Record a recruitment expense entry (excluded for read-only Management)",
        request=RecruitmentCostCreateSerializer,
        responses={201: RecruitmentCostSerializer},
    )
    def post(self, request):
        company = get_object_or_404(Company, id=request.user.company_id)
        serializer = RecruitmentCostCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        job = None
        if data.get("job_id"):
            job = get_object_or_404(Job, id=data["job_id"], company=company)

        cost = RecruitmentCost.objects.create(
            company=company,
            job=job,
            source_code=data.get("source_code", "").strip(),
            category=data["category"],
            description=data["description"].strip(),
            amount_inr=data["amount_inr"],
            incurred_on=data["incurred_on"],
            recorded_by=request.user,
        )
        record_audit_event(
            company=company,
            actor_user=request.user,
            action="analytics.cost_recorded",
            module="analytics",
            target_type="RecruitmentCost",
            target_id=str(cost.id),
            metadata={"amount_inr": cost.amount_inr, "category": cost.category},
            request=request,
        )
        return Response(
            RecruitmentCostSerializer(cost).data, status=status.HTTP_201_CREATED
        )


class TriggerDailyManagementSummaryView(APIView):
    """Trigger the idempotent daily Management KPI digest for own company."""

    permission_classes = [HasAnyStaffPermission]
    permission_options_map = {"POST": ("users_roles_settings.update", "offers.approve")}

    @extend_schema(
        tags=["Analytics & Reports"],
        summary="Send daily Management hiring summary digest",
        request=None,
        responses={200: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        res = send_daily_management_summary(company_id=str(request.user.company_id))
        return Response(res, status=status.HTTP_200_OK)


class AnalyticsSupersetEmbedView(APIView):
    """Issue read-only Superset guest-token embed config locked strictly to tenant/role."""

    permission_classes = [HasDynamicRBACPermission]
    required_permission = "dashboards.read"

    @extend_schema(
        tags=["Analytics & Reports"],
        summary="Fetch Superset embed metadata & RLS-enforced guest token for staff session",
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        scope = getattr(request, "rbac_scope", "all")
        try:
            payload = build_superset_embed_payload(user=request.user, scope=scope)
        except PermissionError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(payload, status=status.HTTP_200_OK)


class ClientAnalyticsDashboardView(APIView):
    """Client Portal: scoped analytics strictly for own company's agency jobs."""

    permission_classes = [IsClientPortalUser]

    @extend_schema(
        tags=["Client Portal"],
        summary="Fetch read-only hiring analytics for own agency jobs",
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        company = get_object_or_404(Company, id=request.user.company_id)
        filters = parse_analytics_filters(request.query_params)
        payload = compute_analytics_dashboard(
            company=company,
            filters=filters,
            scope="all",
            actor_user=request.user,
            agency_only=True,
        )
        return Response(payload, status=status.HTTP_200_OK)


class ClientSupersetEmbedView(APIView):
    """Client Portal: issue Superset embed config locked strictly to client_id + agency jobs."""

    permission_classes = [IsClientPortalUser]

    @extend_schema(
        tags=["Client Portal"],
        summary="Fetch Superset embed metadata & RLS-enforced guest token for client session",
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        try:
            payload = build_superset_embed_payload(user=request.user, scope="own")
        except PermissionError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(payload, status=status.HTTP_200_OK)
