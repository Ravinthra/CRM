import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/lib/api";
import { ReleaseReadinessPage } from "@/pages/ReleaseReadinessPage";

const sampleReadiness: api.DeploymentReadinessResponse = {
  generated_at: "2026-12-02T11:00:00Z",
  company_id: "c1",
  portal_scope: "staff",
  settings_module: "config.settings.staging",
  debug_mode: false,
  database_vendor: "postgresql",
  pending_migrations_count: 0,
  reporting_views_present: [
    "v_report_job_funnel",
    "v_report_source_quality",
    "v_report_recruiter_performance",
  ],
  mysql_reporting_views_present: [
    "v_report_job_funnel",
    "v_report_source_quality",
    "v_report_recruiter_performance",
  ],
  scheduled_jobs: [
    "/jobs/screening",
    "/jobs/reminders",
    "/jobs/no-show",
    "/jobs/offer-expiry",
    "/jobs/recording-cleanup",
  ],
  providers: {
    ai_provider: "gemini",
    speech_provider: "gemini_audio",
    file_storage: "cloudinary",
  },
  marketplace_status: {
    name: "microsoft_marketplace",
    category: "billing_webhook",
    configured_mode: "mock",
    effective_mode: "mock",
    credentials_present: false,
    missing_env_vars: ["MARKETPLACE_WEBHOOK_SECRET"],
    notes: "Configured for mock mode (Phase 1 / 11).",
  },
  integrations_summary: {
    total: 12,
    live_count: 0,
    mock_or_sandbox_count: 12,
  },
  integrations: [
    {
      name: "judge0",
      category: "code_sandbox",
      configured_mode: "mock",
      effective_mode: "mock",
      credentials_present: false,
      missing_env_vars: ["JUDGE0_API_URL", "JUDGE0_AUTH_TOKEN"],
      notes: "Configured for mock mode (Phase 7).",
    },
    {
      name: "microsoft_marketplace",
      category: "billing_webhook",
      configured_mode: "mock",
      effective_mode: "mock",
      credentials_present: false,
      missing_env_vars: ["MARKETPLACE_WEBHOOK_SECRET"],
      notes: "Configured for mock mode (Phase 1 / 11).",
    },
  ],
  security_controls: {
    field_encryption_configured: true,
    secret_key_strong: true,
    https_ssl_redirect: true,
    cors_origins_count: 1,
    azure_key_vault_configured: false,
    app_insights_configured: false,
    retention_default_days: 90,
  },
  artifacts: {
    backend_dockerfile: true,
    frontend_dockerfile: true,
    azure_staging_bicep: true,
    azure_parameters_example: true,
    backup_restore_script_ps1: true,
    backup_restore_script_sh: true,
    staging_deploy_workflow: true,
    rollback_runbook: true,
    azure_prod_compose: true,
    azure_nginx_conf: true,
    deployment_azure_doc: true,
  },
  checks: [
    {
      key: "postgres_primary",
      label: "PostgreSQL Primary Database (Supabase / Azure)",
      passed: true,
      details: "vendor=postgresql, fallback_active=False",
    },
    {
      key: "staging_artifacts_complete",
      label: "Docker, Azure Bicep, Backup Drill & Runbook Artifacts",
      passed: true,
      details: "present=8/8",
    },
  ],
};

describe("Phase 11 Staging, Backup & Marketplace Release Readiness UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  it("renders pre-flight checks, 8/8 infra artifacts, Scheduler jobs & honest mock modes", async () => {
    const spy = vi
      .spyOn(api, "fetchDeploymentReadinessApi")
      .mockResolvedValue(sampleReadiness);

    render(
      <MemoryRouter>
        <ReleaseReadinessPage />
      </MemoryRouter>
    );

    expect(
      await screen.findByRole("heading", { name: /Azure Staging, Backup & Release Readiness/i })
    ).toBeInTheDocument();
    expect(screen.getByText(/POSTGRESQL · 0 pending/i)).toBeInTheDocument();
    expect(screen.getByText(/5 Protected Jobs/i)).toBeInTheDocument();
    expect(
      screen.getByText(/Azure PostgreSQL B1MS & Linux VM Bicep Stack/i)
    ).toBeInTheDocument();
    expect(screen.getByText("/jobs/recording-cleanup")).toBeInTheDocument();
    expect(screen.getAllByText("MOCK").length).toBeGreaterThanOrEqual(2);

    fireEvent.click(screen.getByRole("button", { name: "Refresh Readiness" }));
    await waitFor(() => {
      expect(spy).toHaveBeenCalledTimes(2);
    });
  });

  it("renders error alert cleanly when readiness probe fails", async () => {
    vi.spyOn(api, "fetchDeploymentReadinessApi").mockRejectedValue(new Error("403 Forbidden"));

    render(
      <MemoryRouter>
        <ReleaseReadinessPage />
      </MemoryRouter>
    );

    expect(
      await screen.findByText(/Unable to load staging & deployment readiness checks/i)
    ).toBeInTheDocument();
  });
});
