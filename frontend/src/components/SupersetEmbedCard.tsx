import { embedDashboard } from "@superset-ui/embedded-sdk";
import { useEffect, useRef, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { SupersetEmbedResponse } from "@/lib/api";

interface SupersetEmbedCardProps {
  embed: SupersetEmbedResponse | null;
  onRefresh?: () => void;
  refreshing?: boolean;
  title?: string;
  subtitle?: string;
}

export function SupersetEmbedCard({
  embed,
  onRefresh,
  refreshing = false,
  title = "Apache Superset Live BI (5-Min Auto-Refresh)",
  subtitle = "Direct read-only connection to live crm_report PostgreSQL views (zero Excel imports, zero SQL Lab).",
}: SupersetEmbedCardProps) {
  const mountRef = useRef<HTMLDivElement | null>(null);
  const [embedError, setEmbedError] = useState<string | null>(null);

  const isLiveEmbed = Boolean(
    embed && embed.mode === "live" && embed.guest_token && embed.dashboard_id && embed.superset_url
  );

  useEffect(() => {
    const mountEl = mountRef.current;
    if (!isLiveEmbed || !embed || !mountEl || !embed.guest_token) {
      return;
    }
    let active = true;
    setEmbedError(null);
    mountEl.innerHTML = "";
    try {
      void embedDashboard({
        id: embed.dashboard_id,
        supersetDomain: embed.superset_url,
        mountPoint: mountEl,
        fetchGuestToken: async () => embed.guest_token || "",
        dashboardUiConfig: {
          hideTitle: false,
          filters: { visible: true, expanded: false },
          urlParams: { standalone: 3 },
        },
      }).catch(() => {
        if (active) {
          setEmbedError(
            "Unable to mount live Superset iframe in this browser session; verify SUPERSET_URL CORS/frame-ancestors."
          );
        }
      });
    } catch {
      setEmbedError("Superset embedded SDK failed to initialize.");
    }
    return () => {
      active = false;
      mountEl.innerHTML = "";
    };
  }, [embed, isLiveEmbed]);

  if (!embed) {
    return null;
  }

  const refreshMinutes = Math.max(1, Math.round((embed.refresh_interval_seconds || 300) / 60));

  return (
    <Card className="border-primary-border/80">
      <CardHeader className="pb-3">
        <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-start">
          <div>
            <CardTitle className="flex flex-wrap items-center gap-2 text-base">
              <i className="bi bi-bar-chart-line-fill text-primary" aria-hidden="true" />
              <span>{title}</span>
              <Badge variant={embed.mode === "live" ? "success" : "primary"}>
                Superset: {embed.mode}
              </Badge>
            </CardTitle>
            <CardDescription className="mt-1">{subtitle}</CardDescription>
          </div>
          {onRefresh && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={refreshing}
              onClick={onRefresh}
            >
              {refreshing ? "Refreshing..." : "Refresh BI & KPIs"}
            </Button>
          )}
        </div>
      </CardHeader>
      <CardContent className="space-y-4 text-xs">
        <div className="flex flex-wrap gap-2">
          <Badge variant="neutral">Auto-Refresh: {refreshMinutes} min</Badge>
          <Badge variant="success">
            SQL Lab: {embed.sql_lab_enabled ? "Enabled" : "Disabled (No-Code Analysts)"}
          </Badge>
          <Badge variant="neutral">DB Account: {embed.read_only_db_role} (Read-Only)</Badge>
          <Badge variant="primary">
            RLS Enforced: {embed.rls_enforced ? "Server-Locked" : "Disabled"}
          </Badge>
        </div>

        <div className="rounded-lg border border-border bg-canvas p-3 text-ink-secondary">
          <p className="font-medium text-ink">
            Active Tenant &amp; Role Lock:{" "}
            <code className="text-[11px] text-primary-deep">
              {embed.rls_clauses.map((r) => r.clause).join(" | ")}
            </code>
          </p>
          <p className="mt-1 text-ink-muted">{embed.notes}</p>
        </div>

        {embedError && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-danger">
            {embedError}
          </div>
        )}

        {isLiveEmbed ? (
          <div
            ref={mountRef}
            data-testid="superset-live-container"
            className="min-h-[420px] w-full overflow-hidden rounded-lg border border-border bg-surface"
          />
        ) : (
          <div className="rounded-lg border border-primary-border/60 bg-primary-pale/30 p-3 space-y-2">
            <p className="font-semibold text-primary-deep">
              Anonymized PostgreSQL Reporting Views Exposed to <code>crm_report</code> (
              {embed.reporting_views.length})
            </p>
            <div className="flex flex-wrap gap-1.5">
              {embed.reporting_views.map((viewName) => (
                <Badge key={viewName} variant="neutral">
                  {viewName}
                </Badge>
              ))}
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
