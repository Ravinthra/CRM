"""URL routing for Phase 10 Analytics, SQL Reconciliation, Cost Ledger & Exports."""

from __future__ import annotations

from django.urls import path

from apps.analytics.views import (
    AnalyticsDashboardView,
    AnalyticsExportView,
    AnalyticsReconcileView,
    AnalyticsSupersetEmbedView,
    ClientAnalyticsDashboardView,
    ClientSupersetEmbedView,
    RecruitmentCostListCreateView,
    TriggerDailyManagementSummaryView,
)

urlpatterns = [
    path("analytics/dashboard/", AnalyticsDashboardView.as_view(), name="analytics-dashboard"),
    path("analytics/reconcile/", AnalyticsReconcileView.as_view(), name="analytics-reconcile"),
    path("analytics/export/", AnalyticsExportView.as_view(), name="analytics-export"),
    path("analytics/superset/", AnalyticsSupersetEmbedView.as_view(), name="analytics-superset"),
    path("analytics/costs/", RecruitmentCostListCreateView.as_view(), name="analytics-costs"),
    path(
        "analytics/daily-summary/",
        TriggerDailyManagementSummaryView.as_view(),
        name="analytics-daily-summary",
    ),
    path("client/analytics/", ClientAnalyticsDashboardView.as_view(), name="client-analytics"),
    path("client/analytics/superset/", ClientSupersetEmbedView.as_view(), name="client-superset"),
]
