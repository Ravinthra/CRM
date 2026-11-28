import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { fetchClientPortalSummaryApi, type PortalSummaryResponse } from "@/lib/api";
import { useAuth } from "@/lib/auth";

export function ClientPortalPage() {
  const { logout } = useAuth();
  const navigate = useNavigate();
  const [summary, setSummary] = useState<PortalSummaryResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void fetchClientPortalSummaryApi()
      .then(setSummary)
      .catch(() => setError("Unable to load Client Portal workspace."));
  }, []);

  const handleLogout = async () => {
    await logout();
    navigate("/client/login");
  };

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="border-b border-border bg-surface">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-4 py-3 sm:px-6">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary text-white">
              <i className="bi bi-briefcase-fill" aria-hidden="true" />
            </span>
            <div>
              <p className="text-sm font-semibold text-ink">Agency Client Portal</p>
              <p className="text-xs text-ink-muted">
                {summary?.company.name || "Isolated Client Session"}
              </p>
            </div>
          </div>
          <Button variant="outline" size="sm" onClick={() => void handleLogout()}>
            Sign Out
          </Button>
        </div>
      </header>

      <main className="mx-auto max-w-5xl space-y-5 px-4 py-8 sm:px-6">
        {error && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-danger">
            {error}
          </div>
        )}
        {summary && (
          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle>Welcome, {summary.user.full_name}</CardTitle>
                  <CardDescription>{summary.user.email}</CardDescription>
                </div>
                <Badge variant="primary">Portal: CLIENT</Badge>
              </div>
            </CardHeader>
            <CardContent className="space-y-3 text-sm text-ink-secondary">
              <p>{summary.phase_note}</p>
              <div className="rounded-lg border border-primary-border bg-primary-pale/50 p-3 text-xs text-primary-deep">
                Security boundary active: Client tokens are strictly separated from Staff CRM
                screens and can only view explicitly shared candidates (Phase 8).
              </div>
            </CardContent>
          </Card>
        )}
      </main>
    </div>
  );
}
