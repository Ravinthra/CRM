import { useCallback, useEffect, useState } from "react";

import { BlurFade } from "@/components/magicui/blur-fade";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { apiBaseUrl, fetchSystemStatus, type SystemStatusResponse } from "@/lib/api";

const PORTAL_ARCHITECTURE = [
  {
    title: "Staff CRM Workspace",
    route: "/app (Phase 1)",
    roles: "Admin, HR Manager, Recruiter, Interviewer, Management",
    auth: "Password + Passkey / TOTP Backup + Dynamic RBAC",
    icon: "bi-building-check",
  },
  {
    title: "Client Review Portal",
    route: "/client (Phase 1 & 8)",
    roles: "Agency Client Users",
    auth: "24h Direct Setup Code -> Password + Passkey",
    icon: "bi-briefcase",
  },
  {
    title: "Candidate & Career Portal",
    route: "/careers · /candidate (Phase 1 & 2)",
    roles: "Applicants & Candidates",
    auth: "Public Jobs + Password / Passkey + DPDP Consent",
    icon: "bi-person-badge",
  },
];

function modeVariant(mode: string): "success" | "primary" | "warning" {
  if (mode === "live") return "success";
  if (mode === "sandbox") return "primary";
  return "warning";
}

export function SystemReadinessPage() {
  const [statusData, setStatusData] = useState<SystemStatusResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const loadDiagnostics = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchSystemStatus();
      setStatusData(data);
    } catch (err) {
      const message =
        err instanceof Error
          ? err.message
          : "Unable to reach Django API diagnostics endpoint.";
      setError(message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDiagnostics();
  }, [loadDiagnostics]);

  const swaggerUrl = `${apiBaseUrl || ""}/api/docs/`;

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="sticky top-0 z-20 border-b border-border bg-surface">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary text-white">
              <i className="bi bi-diagram-3-fill text-base" aria-hidden="true" />
            </div>
            <div>
              <p className="text-sm font-semibold text-ink sm:text-base">
                Recruitment &amp; Staffing CRM
              </p>
              <p className="text-xs text-ink-muted">
                Multi-Tenant AI Hiring Platform · Blue &amp; White Design System
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="primary">
              <i className="bi bi-layers" aria-hidden="true" />
              Phase 0 Scaffold
            </Badge>
            <Button variant="outline" size="sm" asChild>
              <a href={swaggerUrl} target="_blank" rel="noreferrer">
                <i className="bi bi-file-earmark-code" aria-hidden="true" />
                OpenAPI / Swagger
              </a>
            </Button>
            <Button size="sm" onClick={() => void loadDiagnostics()} disabled={loading}>
              <i className="bi bi-arrow-clockwise" aria-hidden="true" />
              {loading ? "Checking..." : "Refresh Health"}
            </Button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl space-y-6 px-4 py-6 sm:px-6 sm:py-8">
        <BlurFade delay={0.02}>
          <section className="rounded-xl border border-primary-border bg-surface p-5 shadow-card sm:p-6">
            <div className="flex flex-col justify-between gap-4 md:flex-row md:items-center">
              <div className="space-y-1.5">
                <span className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-primary">
                  <i className="bi bi-shield-lock" aria-hidden="true" />
                  Phase 0 · Architecture &amp; Infrastructure Foundation
                </span>
                <h1 className="text-xl font-bold tracking-tight text-ink sm:text-2xl">
                  System Readiness &amp; Integration Diagnostics
                </h1>
                <p className="max-w-3xl text-sm text-ink-secondary">
                  Live probe of Django REST Framework, PostgreSQL / fallback status, protected{" "}
                  <code>/jobs/*</code> cron scheduler, the single shared AI Gateway, and provider
                  adapters (Gemini, Cloudinary, Brevo, Judge0).
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                {statusData && (
                  <Badge
                    variant={
                      statusData.status === "ready"
                        ? "success"
                        : statusData.status === "degraded"
                          ? "warning"
                          : "danger"
                    }
                  >
                    <i className="bi bi-activity" aria-hidden="true" />
                    System: {statusData.status.toUpperCase()}
                  </Badge>
                )}
              </div>
            </div>
          </section>
        </BlurFade>

        {loading && !statusData && (
          <Card aria-busy="true" aria-label="Loading system diagnostics">
            <CardContent className="flex items-center gap-3 p-6 text-sm text-ink-secondary">
              <i className="bi bi-hourglass-split text-primary" aria-hidden="true" />
              Connecting to backend health diagnostics at <code>/api/v1/system/status/</code>...
            </CardContent>
          </Card>
        )}

        {error && (
          <Card className="border-red-200 bg-red-50/50" role="alert">
            <CardContent className="flex flex-col justify-between gap-3 p-5 sm:flex-row sm:items-center">
              <div className="space-y-1">
                <p className="text-sm font-semibold text-danger">
                  <i className="bi bi-exclamation-triangle-fill mr-1.5" aria-hidden="true" />
                  Backend diagnostics unreachable
                </p>
                <p className="text-xs text-ink-secondary">{error}</p>
              </div>
              <Button variant="outline" size="sm" onClick={() => void loadDiagnostics()}>
                Retry Connection
              </Button>
            </CardContent>
          </Card>
        )}

        {statusData && (
          <>
            <section
              aria-label="Core infrastructure health"
              className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4"
            >
              <Card>
                <CardHeader className="pb-2">
                  <CardDescription>Database Target (PostgreSQL)</CardDescription>
                  <CardTitle className="flex items-center justify-between">
                    <span>
                      {statusData.database.is_postgres
                        ? "PostgreSQL Active"
                        : statusData.database.is_mysql
                          ? "MySQL 8 (Legacy)"
                          : "Offline Fallback"}
                    </span>
                    <Badge
                      variant={
                        statusData.database.is_postgres || statusData.database.is_mysql
                          ? "success"
                          : "warning"
                      }
                    >
                      {statusData.database.reachable ? "Reachable" : "Down"}
                    </Badge>
                  </CardTitle>
                </CardHeader>
                <CardContent className="text-xs text-ink-muted">
                  Engine: <code className="text-ink-secondary">{statusData.database.engine}</code>
                  {statusData.database.fallback_active && (
                    <p className="mt-1 text-warning">
                      SQLite dev/test fallback active (no PostgreSQL / Supabase connection configured).
                    </p>
                  )}
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-2">
                  <CardDescription>Cron Scheduler (/jobs/*)</CardDescription>
                  <CardTitle className="flex items-center justify-between">
                    <span>{statusData.scheduler.scheduled_jobs.length} Endpoints</span>
                    <Badge
                      variant={statusData.scheduler.job_secret_configured ? "success" : "warning"}
                    >
                      {statusData.scheduler.job_secret_configured
                        ? "Secret Ready"
                        : "Secret Pending"}
                    </Badge>
                  </CardTitle>
                </CardHeader>
                <CardContent className="text-xs text-ink-muted">
                  Mode: <code>{statusData.scheduler.mode}</code> (`pg_cron` + `pg_net` / Azure cron).
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-2">
                  <CardDescription>Active Provider Adapters</CardDescription>
                  <CardTitle className="flex items-center justify-between">
                    <span>{statusData.providers.ai_provider.toUpperCase()}</span>
                    <Badge variant="primary">{statusData.providers.file_storage}</Badge>
                  </CardTitle>
                </CardHeader>
                <CardContent className="text-xs text-ink-muted">
                  AI: <code>{statusData.providers.ai_provider}</code> · Speech:{" "}
                  <code>{statusData.providers.speech_provider}</code> · Files:{" "}
                  <code>{statusData.providers.file_storage}</code>
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-2">
                  <CardDescription>Shared AI Gateway</CardDescription>
                  <CardTitle className="flex items-center justify-between">
                    <span>Single Entry</span>
                    <Badge variant={modeVariant(statusData.ai_gateway.effective_mode)}>
                      {statusData.ai_gateway.effective_mode.toUpperCase()}
                    </Badge>
                  </CardTitle>
                </CardHeader>
                <CardContent className="text-xs text-ink-muted">
                  Filters {statusData.ai_gateway.protected_attributes_filtered.length} protected
                  attributes automatically.
                </CardContent>
              </Card>
            </section>

            <section aria-label="Portal architecture overview" className="grid gap-4 md:grid-cols-3">
              {PORTAL_ARCHITECTURE.map((portal) => (
                <Card key={portal.title}>
                  <CardHeader>
                    <div className="mb-1 flex items-center justify-between">
                      <span className="flex h-8 w-8 items-center justify-center rounded-md bg-primary-pale text-primary">
                        <i className={`bi ${portal.icon}`} aria-hidden="true" />
                      </span>
                      <Badge variant="neutral">{portal.route}</Badge>
                    </div>
                    <CardTitle>{portal.title}</CardTitle>
                    <CardDescription>{portal.roles}</CardDescription>
                  </CardHeader>
                  <CardContent className="text-xs text-ink-secondary">
                    <i className="bi bi-key mr-1 text-primary" aria-hidden="true" />
                    {portal.auth}
                  </CardContent>
                </Card>
              ))}
            </section>

            <Card>
              <CardHeader>
                <CardTitle>Integration Adapters (Honest Readiness Status)</CardTitle>
                <CardDescription>
                  External integrations remain strictly labeled as mock, sandbox, or live until
                  verified credentials are supplied.
                </CardDescription>
              </CardHeader>
              <CardContent>
                {/* Phone card stack (avoids horizontal table clipping on 390px viewports) */}
                <div className="space-y-3 sm:hidden">
                  {statusData.integrations.map((item) => (
                    <div
                      key={item.name}
                      className="rounded-lg border border-border bg-canvas/60 p-3"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-sm font-semibold text-ink">{item.name}</span>
                        <Badge variant={modeVariant(item.effective_mode)}>
                          {item.effective_mode.toUpperCase()}
                        </Badge>
                      </div>
                      <p className="mt-1 text-xs font-medium text-ink-secondary">{item.category}</p>
                      <p className="mt-1 text-xs text-ink-muted">{item.notes}</p>
                    </div>
                  ))}
                </div>

                {/* Tablet and desktop data table */}
                <div className="hidden overflow-x-auto sm:block">
                  <table className="w-full border-collapse text-left text-sm">
                    <thead>
                      <tr className="border-b border-border bg-surface-muted text-xs font-semibold uppercase tracking-wide text-ink-secondary">
                        <th className="px-3 py-2.5">Integration</th>
                        <th className="px-3 py-2.5">Category</th>
                        <th className="px-3 py-2.5">Effective Mode</th>
                        <th className="px-3 py-2.5">Notes</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {statusData.integrations.map((item) => (
                        <tr key={item.name} className="hover:bg-primary-pale/40">
                          <td className="px-3 py-2.5 font-medium text-ink">{item.name}</td>
                          <td className="px-3 py-2.5 text-ink-secondary">{item.category}</td>
                          <td className="px-3 py-2.5">
                            <Badge variant={modeVariant(item.effective_mode)}>
                              {item.effective_mode.toUpperCase()}
                            </Badge>
                          </td>
                          <td className="px-3 py-2.5 text-xs text-ink-muted">{item.notes}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </CardContent>
            </Card>
          </>
        )}
      </main>
    </div>
  );
}
