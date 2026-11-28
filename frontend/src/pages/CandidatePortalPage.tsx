import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  fetchCandidatePortalSummaryApi,
  submitCandidateConsentApi,
  type PortalSummaryResponse,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

export function CandidatePortalPage() {
  const { logout } = useAuth();
  const navigate = useNavigate();
  const [summary, setSummary] = useState<PortalSummaryResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadSummary = useCallback(async () => {
    try {
      const data = await fetchCandidatePortalSummaryApi();
      setSummary(data);
    } catch {
      setError("Unable to load Candidate Portal.");
    }
  }, []);

  useEffect(() => {
    void loadSummary();
  }, [loadSummary]);

  const handleLogout = async () => {
    await logout();
    navigate("/candidate/login");
  };

  const handleRecordConsent = async (accepted: boolean) => {
    try {
      await submitCandidateConsentApi({ consent_type: "data_use", accepted });
      await loadSummary();
    } catch {
      setError("Failed to update consent record.");
    }
  };

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="border-b border-border bg-surface">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-4 py-3 sm:px-6">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary text-white">
              <i className="bi bi-person-badge-fill" aria-hidden="true" />
            </span>
            <div>
              <p className="text-sm font-semibold text-ink">Candidate Portal</p>
              <p className="text-xs text-ink-muted">
                {summary?.company.name || "Isolated Candidate Session"}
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
          <>
            <Card>
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <CardTitle>Welcome, {summary.user.full_name}</CardTitle>
                    <CardDescription>
                      {summary.user.email} · Mobile: {summary.user.phone_masked || "Not provided"}
                    </CardDescription>
                  </div>
                  <Badge variant="primary">Portal: CANDIDATE</Badge>
                </div>
              </CardHeader>
              <CardContent className="text-sm text-ink-secondary">
                {summary.phase_note}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>DPDP Act 2023 Consent History</CardTitle>
                <CardDescription>
                  Explicit consent ledger stored per company tenant.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" onClick={() => void handleRecordConsent(true)}>
                    Confirm Data Use Consent
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => void handleRecordConsent(false)}
                  >
                    Withdraw Data Use Consent
                  </Button>
                </div>
                <ul className="space-y-2 text-xs">
                  {(summary.consents || []).map((c) => (
                    <li
                      key={c.id}
                      className="flex items-center justify-between rounded border border-border bg-canvas px-3 py-2"
                    >
                      <span>
                        <strong>{c.consent_type}</strong> ({c.policy_version})
                      </span>
                      <Badge variant={c.accepted ? "success" : "warning"}>
                        {c.accepted ? "Accepted" : "Withdrawn"}
                      </Badge>
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          </>
        )}
      </main>
    </div>
  );
}
