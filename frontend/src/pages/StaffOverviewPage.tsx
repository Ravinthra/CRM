import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { NumberTicker } from "@/components/magicui/number-ticker";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { fetchAnalyticsDashboardApi, type AnalyticsDashboardResponse } from "@/lib/api";
import { useAuth } from "@/lib/auth";

export function StaffOverviewPage() {
  const { user, hasPermission } = useAuth();
  const canViewAnalytics = hasPermission("dashboards.read");
  const permEntries = Object.entries(user?.permissions || {});
  const [analytics, setAnalytics] = useState<AnalyticsDashboardResponse | null>(null);

  useEffect(() => {
    if (!canViewAnalytics) return;
    let active = true;
    void fetchAnalyticsDashboardApi()
      .then((data) => {
        if (active) setAnalytics(data);
      })
      .catch(() => {
        // Overview degrades gracefully when analytics summary is unavailable
      });
    return () => {
      active = false;
    };
  }, [canViewAnalytics]);

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-primary-border bg-surface p-5 shadow-card sm:p-6">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-primary">
              M1 Platform Workspace
            </p>
            <h1 className="mt-1 text-xl font-bold text-ink sm:text-2xl">
              Welcome, {user?.full_name}
            </h1>
            <p className="mt-1 text-sm text-ink-secondary">
              Company: <strong>{user?.company?.name}</strong> (<code>{user?.company?.slug}</code>)
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Badge variant="primary">
              Plan: {user?.company?.subscription_plan?.toUpperCase()}
            </Badge>
            <Badge variant="success">
              Status: {user?.company?.subscription_status?.toUpperCase()}
            </Badge>
          </div>
        </div>
      </section>

      <section className="grid gap-4 sm:grid-cols-3">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Assigned Roles</CardDescription>
            <CardTitle>{user?.roles.join(", ") || "None"}</CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-ink-muted">
            Resolved dynamically from <code>user_roles</code> in PostgreSQL.
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Granted Permissions</CardDescription>
            <CardTitle>{permEntries.length}</CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-ink-muted">
            Active capabilities evaluated against <code>role_permissions</code>.
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Phone (Masked PII)</CardDescription>
            <CardTitle>{user?.phone_masked || "Not set"}</CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-ink-muted">
            Encrypted at rest via Fernet; normalized to <code>+91</code>.
          </CardContent>
        </Card>
      </section>

      {analytics && (
        <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Card className="border-primary-border bg-primary-pale/30">
            <CardHeader className="pb-2">
              <CardDescription>Open Jobs</CardDescription>
              <CardTitle className="text-primary">
                <NumberTicker value={analytics.kpis.open_jobs} />
              </CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-ink-secondary">
              Total Applications: <strong>{analytics.kpis.total_applications}</strong>
            </CardContent>
          </Card>

          <Card className="border-primary-border bg-primary-pale/30">
            <CardHeader className="pb-2">
              <CardDescription>Shortlist Rate</CardDescription>
              <CardTitle className="text-primary">
                <NumberTicker value={analytics.kpis.shortlist_rate_pct} decimals={1} suffix="%" />
              </CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-ink-secondary">
              Aptitude Pass Rate: <strong>{analytics.kpis.aptitude_pass_rate_pct}%</strong>
            </CardContent>
          </Card>

          <Card className="border-primary-border bg-primary-pale/30">
            <CardHeader className="pb-2">
              <CardDescription>Offers Accepted / Joined</CardDescription>
              <CardTitle className="text-primary">
                <NumberTicker value={analytics.offers.accepted} /> /{" "}
                <NumberTicker value={analytics.joinings.joined} />
              </CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-ink-secondary">
              Pending Integrity Flags:{" "}
              <strong>{analytics.kpis.integrity_flags_pending_review}</strong>
            </CardContent>
          </Card>

          <Card className="border-primary-border bg-primary-pale/30">
            <CardHeader className="pb-2">
              <CardDescription>Live Funnel &amp; Exports</CardDescription>
              <CardTitle className="text-base">Analytics &amp; Reports</CardTitle>
            </CardHeader>
            <CardContent className="text-xs">
              <Link to="/app/analytics" className="font-semibold text-primary hover:underline">
                Open Full Analytics Dashboard →
              </Link>
            </CardContent>
          </Card>
        </section>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Effective Dynamic Permissions</CardTitle>
          <CardDescription>
            Live database-resolved permissions and data scopes for your session.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {permEntries.length === 0 ? (
            <p className="text-sm text-ink-muted">No module permissions assigned yet.</p>
          ) : (
            <div className="flex flex-wrap gap-2">
              {permEntries.map(([code, scope]) => (
                <Badge key={code} variant="neutral">
                  <span>{code}</span>
                  <span className="text-primary">({scope})</span>
                </Badge>
              ))}
            </div>
          )}
          <div className="mt-4 border-t border-border pt-4 text-xs text-ink-secondary">
            Need to modify role scopes?{" "}
            <Link to="/app/roles" className="font-medium text-primary hover:underline">
              Open Permissions Matrix
            </Link>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
