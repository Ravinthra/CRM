import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  approveClientPortalJobApi,
  fetchClientPortalJobsApi,
  fetchClientPortalSummaryApi,
  type JobRecord,
  type PortalSummaryResponse,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatInrCtc } from "@/lib/utils";

export function ClientPortalPage() {
  const { logout } = useAuth();
  const navigate = useNavigate();
  const [summary, setSummary] = useState<PortalSummaryResponse | null>(null);
  const [agencyJobs, setAgencyJobs] = useState<JobRecord[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    try {
      const [sumData, jobsData] = await Promise.all([
        fetchClientPortalSummaryApi(),
        fetchClientPortalJobsApi(),
      ]);
      setSummary(sumData);
      setAgencyJobs(jobsData);
    } catch {
      setError("Unable to load Client Portal workspace.");
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleLogout = async () => {
    await logout();
    navigate("/client/login");
  };

  const handleApproveJob = async (jobId: string) => {
    setError(null);
    setNotice(null);
    try {
      const updated = await approveClientPortalJobApi(jobId, "Approved via Client Portal");
      setAgencyJobs((prev) => prev.map((j) => (j.id === jobId ? updated : j)));
      setNotice(`Job post "${updated.title}" approved and published.`);
    } catch {
      setError("Unable to approve job post.");
    }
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
        {notice && (
          <div role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-700">
            {notice}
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
                screens and only display agency requisitions belonging to your company.
              </div>
            </CardContent>
          </Card>
        )}

        <Card>
          <CardHeader>
            <CardTitle>Agency Job Requisitions ({agencyJobs.length})</CardTitle>
            <CardDescription>
              Review and approve agency job posts queued for publication.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {agencyJobs.length === 0 ? (
              <p className="text-xs text-ink-muted">
                No agency jobs assigned to your organization yet.
              </p>
            ) : (
              agencyJobs.map((job) => (
                <div
                  key={job.id}
                  className="flex flex-col justify-between gap-3 rounded-lg border border-border bg-canvas p-3.5 text-xs sm:flex-row sm:items-center"
                >
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-bold text-ink">{job.title}</span>
                      <Badge variant={job.status === "open" ? "success" : "warning"}>
                        {job.status}
                      </Badge>
                    </div>
                    <p className="text-ink-secondary">
                      {job.location} · {formatInrCtc(job.salary_min_inr, job.salary_max_inr)} ·{" "}
                      {job.openings_count} opening(s)
                    </p>
                  </div>
                  {job.status === "pending_approval" && (
                    <Button size="sm" onClick={() => void handleApproveJob(job.id)}>
                      Approve Job Post
                    </Button>
                  )}
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </main>
    </div>
  );
}
