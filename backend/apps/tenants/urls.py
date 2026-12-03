"""Tenant URL routes."""

from django.urls import path

from apps.tenants.views import (
    AuditLogAsyncExportView,
    AuditLogExportCSVView,
    AuditLogListView,
    CompanyDetailView,
    CompanyUserDetailView,
    CompanyUserSetupCodeView,
    CompanyUsersListCreateView,
    ExportArtifactDownloadView,
    MarketplaceWebhookView,
    NotificationListView,
    NotificationMarkReadView,
    SuperAdminCompanyListCreateView,
    SuperAdminMarketplaceEventListView,
    TemplateDetailView,
    TemplateListCreateView,
)

urlpatterns = [
    path("company/", CompanyDetailView.as_view(), name="company-detail"),
    path("users/", CompanyUsersListCreateView.as_view(), name="company-users"),
    path("users/<uuid:user_id>/", CompanyUserDetailView.as_view(), name="company-user-detail"),
    path(
        "users/<uuid:user_id>/setup-code/",
        CompanyUserSetupCodeView.as_view(),
        name="company-user-setup-code",
    ),
    path("templates/", TemplateListCreateView.as_view(), name="templates-list-create"),
    path("templates/<uuid:template_id>/", TemplateDetailView.as_view(), name="template-detail"),
    path("notifications/", NotificationListView.as_view(), name="notifications-list"),
    path(
        "notifications/<uuid:notification_id>/read/",
        NotificationMarkReadView.as_view(),
        name="notification-mark-read",
    ),
    path("audit-logs/", AuditLogListView.as_view(), name="audit-logs-list"),
    path("audit-logs/export/", AuditLogExportCSVView.as_view(), name="audit-logs-export"),
    path(
        "audit-logs/export-async/",
        AuditLogAsyncExportView.as_view(),
        name="audit-logs-export-async",
    ),
    path(
        "exports/<uuid:export_id>/download/",
        ExportArtifactDownloadView.as_view(),
        name="export-artifact-download",
    ),
    path("webhooks/marketplace/", MarketplaceWebhookView.as_view(), name="marketplace-webhook"),
    path(
        "superadmin/companies/",
        SuperAdminCompanyListCreateView.as_view(),
        name="superadmin-companies",
    ),
    path(
        "superadmin/marketplace-events/",
        SuperAdminMarketplaceEventListView.as_view(),
        name="superadmin-marketplace-events",
    ),
]
