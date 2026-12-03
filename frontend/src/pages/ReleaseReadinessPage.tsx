import { useCallback, useEffect, useState } from "react";

import { BlurFade } from "@/components/magicui/blur-fade";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  fetchDeploymentReadinessApi,
  type DeploymentReadinessResponse,
} from "@/lib/api";

function modeVariant(mode: string): "success" | "primary" | "warning" {
  if (mode === "live") return "success";
  if (mode === "sandbox") return "primary";
  return "warning";
}

const ARTIFACT_LABELS: Record<string, string> = {
  backend_dockerfile: "Backend Dockerfile (WeasyPrint + Gunicorn)",
  frontend_dockerfile: "Frontend Dockerfile (Vite + Nginx SPA)",
  azure_staging_bicep: "Azure PostgreSQL B1MS & Linux VM Bicep Stack",
  azure_parameters_example: "Azure Parameter Placeholder Template",
  backup_restore_script_ps1: "PostgreSQL Backup & Restore Drill (.ps1)",
  backup_restore_script_sh: "PostgreSQL Backup & Restore Drill (.sh)",
  staging_deploy_workflow: "GitHub Staging Gated Deploy Workflow",
  rollback_runbook: "Staging Deployment & Rollback Runbook",
  postgres_roles_script: "PostgreSQL 5-Role Grants (.sql.example)",
  pg_cron_jobs_sql: "Supabase pg_cron + pg_net Schedule (.sql.example)",
  scheduler_cron_script: "Linux / Azure Cron Job Runner (.sh)",
  superset_config: "Apache Superset No-Redis Cache Config (.py)",
  superset_bootstrap: "Apache Superset Read-Only crm_report Bootstrap",
  azure_prod_compose: "Azure 8 GB Linux Host Production Compose (.yml)",
  azure_nginx_conf: "Azure Edge Nginx Proxy & /jobs/* Lock (.conf)",
  deployment_azure_doc: "Azure Production Deployment Guide (.md)",
};

export function ReleaseReadinessPage() {
  const [readiness, setReadiness] = useState<DeploymentReadinessResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadReadiness = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchDeploymentReadinessApi();
      setReadiness(data);
    } catch {
      setError("Unable to load staging & deployment readiness checks.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadReadiness();
  }, [loadReadiness]);

  return (
    <div className="space-y-6">
      <section className="flex flex-col justify-between gap-4 rounded-xl border border-primary-border bg-surface p-5 shadow-card sm:flex-row sm:items-center">
        <div>
          <h1 className="text-xl font-bold text-ink">
            Azure Staging, Backup &amp; Release Readiness
          </h1>
          <p className="mt-1 text-xs text-ink-secondary">
            Pre-flight verification of PostgreSQL migrations, anonymized reporting views, protected{" "}
            <code>/jobs/*</code> cron endpoints, container/Bicep artifacts, and honest provider modes.
          </p>
        </div>
        <Button
          type="button"
          size="sm"
          disabled={loading}
          onClick={() => void loadReadiness()}
        >
          {loading ? "Checking..." : "Refresh Readiness"}
        </Button>
      </section>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-danger"
        >
          {error}
        </div>
      )}

      {loading && !readiness ? (
        <Card>
          <CardContent className="p-6 text-sm text-ink-muted">
            Running Phase 11 deployment readiness checks...
          </CardContent>
        </Card>
      ) : (
        readiness && (
          <>
            <BlurFade delay={0.03}>
              <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Database &amp; Migrations</CardDescription>
                    <CardTitle className="text-xl text-primary">
                      {readiness.database_vendor.toUpperCase()} · {readiness.pending_migrations_count} pending
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-ink-secondary">
                    Reporting Views:{" "}
                    <strong>
                      {(readiness.reporting_views_present ?? readiness.mysql_reporting_views_present).length}
                      /10
                    </strong>{" "}
                    (<code>v_report_*</code>)
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Cron Scheduler (/jobs/*)</CardDescription>
                    <CardTitle className="text-xl text-primary">
                      {readiness.scheduled_jobs.length} Protected Jobs
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-ink-secondary">
                    Invoked by Supabase <code>pg_cron</code> / Azure cron for screening, reminders,
                    no-shows, expiry, and retention.
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>External Adapters</CardDescription>
                    <CardTitle className="text-xl text-primary">
                      {readiness.integrations_summary.live_count} Live /{" "}
                      {readiness.integrations_summary.mock_or_sandbox_count} Mock
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-ink-secondary">
                    Settings: <code>{readiness.settings_module}</code>
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Microsoft Marketplace</CardDescription>
                    <CardTitle className="flex items-center justify-between text-xl">
                      <span className="text-primary">Webhook Ready</span>
                      <Badge variant={modeVariant(readiness.marketplace_status.effective_mode)}>
                        {readiness.marketplace_status.effective_mode.toUpperCase()}
                      </Badge>
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-ink-secondary">
                    Partner credentials required before flipping from mock to live billing sync.
                  </CardContent>
                </Card>
              </section>
            </BlurFade>

            {/* Pre-Flight Checklist */}
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Staging Pre-Flight Checks</CardTitle>
                <CardDescription>
                  Runtime and artifact verification across database, security, worker schedule, and
                  rollback tooling.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-2.5 text-xs">
                {readiness.checks.map((chk) => (
                  <div
                    key={chk.key}
                    className="flex flex-col justify-between gap-2 rounded-lg border border-border bg-canvas px-3.5 py-2.5 sm:flex-row sm:items-center"
                  >
                    <div>
                      <p className="font-semibold text-ink">{chk.label}</p>
                      <p className="text-ink-secondary">{chk.details}</p>
                    </div>
                    <Badge variant={chk.passed ? "success" : "warning"}>
                      {chk.passed ? "PASS" : "ATTENTION"}
                    </Badge>
                  </div>
                ))}
              </CardContent>
            </Card>

            {/* Infrastructure Artifacts & Security Posture */}
            <section className="grid grid-cols-1 gap-6 lg:grid-cols-2">
              <Card>
                <CardHeader>
                  <CardTitle className="text-base">
                    Container, Azure Bicep &amp; Backup Artifacts
                  </CardTitle>
                  <CardDescription>
                    Declarative Azure Container Apps topology, CI deploy gate, and backup drill scripts.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-2 text-xs">
                  {Object.entries(readiness.artifacts).map(([key, exists]) => (
                    <div
                      key={key}
                      className="flex items-center justify-between rounded border border-border bg-surface px-3 py-2"
                    >
                      <span className="font-medium text-ink">
                        {ARTIFACT_LABELS[key] || key}
                      </span>
                      <Badge variant={exists ? "success" : "danger"}>
                        {exists ? "Present" : "Missing"}
                      </Badge>
                    </div>
                  ))}
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle className="text-base">
                    Security Hardening &amp; Scheduled Tasks
                  </CardTitle>
                  <CardDescription>
                    Non-secret posture summary for encryption, Key Vault, HTTPS, and{" "}
                    <code>pg_cron</code> / Azure cron endpoints.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-4 text-xs">
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    <div className="rounded border border-border bg-canvas px-3 py-2">
                      Fernet Key Valid:{" "}
                      <strong>
                        {readiness.security_controls.field_encryption_configured ? "Yes" : "No"}
                      </strong>
                    </div>
                    <div className="rounded border border-border bg-canvas px-3 py-2">
                      Azure Key Vault:{" "}
                      <strong>
                        {readiness.security_controls.azure_key_vault_configured
                          ? "Configured"
                          : "Pending Staging"}
                      </strong>
                    </div>
                    <div className="rounded border border-border bg-canvas px-3 py-2">
                      HTTPS Redirect:{" "}
                      <strong>
                        {readiness.security_controls.https_ssl_redirect ? "Enabled" : "Local HTTP"}
                      </strong>
                    </div>
                    <div className="rounded border border-border bg-canvas px-3 py-2">
                      Retention Default:{" "}
                      <strong>{readiness.security_controls.retention_default_days} Days</strong>
                    </div>
                  </div>
                  <div className="space-y-1.5">
                    <p className="font-semibold text-ink">Protected /jobs/* Scheduler Endpoints</p>
                    <div className="flex flex-wrap gap-1.5">
                      {readiness.scheduled_jobs.map((jobPath) => (
                        <Badge key={jobPath} variant="primary">
                          {jobPath}
                        </Badge>
                      ))}
                    </div>
                  </div>
                </CardContent>
              </Card>
            </section>

            {/* Honest Adapter Table */}
            <Card>
              <CardHeader>
                <CardTitle className="text-base">
                  Integration Mode Matrix (Mock vs Sandbox vs Live)
                </CardTitle>
                <CardDescription>
                  No external integration is reported live without validated runtime prerequisites and
                  credentials.
                </CardDescription>
              </CardHeader>
              <CardContent className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-border text-ink-secondary">
                      <th className="py-2 pr-3 font-semibold">Adapter</th>
                      <th className="py-2 pr-3 font-semibold">Category</th>
                      <th className="py-2 pr-3 font-semibold">Effective Mode</th>
                      <th className="py-2 font-semibold">Missing Prerequisites / Notes</th>
                    </tr>
                  </thead>
                  <tbody>
                    {readiness.integrations.map((item) => (
                      <tr key={item.name} className="border-b border-border last:border-0">
                        <td className="py-2 pr-3 font-medium text-ink">{item.name}</td>
                        <td className="py-2 pr-3 text-ink-secondary">{item.category}</td>
                        <td className="py-2 pr-3">
                          <Badge variant={modeVariant(item.effective_mode)}>
                            {item.effective_mode.toUpperCase()}
                          </Badge>
                        </td>
                        <td className="py-2 text-ink-secondary">{item.notes}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </CardContent>
            </Card>
          </>
        )
      )}
    </div>
  );
}
