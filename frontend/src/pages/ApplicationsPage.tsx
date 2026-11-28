import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  downloadPrivateCvBlobApi,
  fetchCandidateDetailApi,
  fetchCandidatesListApi,
  fetchCompanyApplicationsApi,
  issueCvDownloadLinkApi,
  updateApplicationStatusApi,
  type ApplicationRecord,
  type CandidateDetailRecord,
  type CandidateListRecord,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { triggerBlobDownload } from "@/lib/utils";

export function ApplicationsPage() {
  const { hasPermission } = useAuth();
  const canUpdate = hasPermission("candidates.update");

  const [tab, setTab] = useState<"applications" | "candidates">("applications");
  const [statusFilter, setStatusFilter] = useState("");
  const [applications, setApplications] = useState<ApplicationRecord[]>([]);
  const [candidates, setCandidates] = useState<CandidateListRecord[]>([]);
  const [selectedCandidate, setSelectedCandidate] = useState<CandidateDetailRecord | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [apps, cands] = await Promise.all([
        fetchCompanyApplicationsApi(statusFilter || undefined),
        fetchCandidatesListApi(),
      ]);
      setApplications(apps);
      setCandidates(cands);
    } catch {
      setError("Unable to load company applications or candidates.");
    } finally {
      setLoading(false);
    }
  }, [statusFilter]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleDownloadCv = async (app: ApplicationRecord) => {
    setError(null);
    try {
      const signed = await issueCvDownloadLinkApi(app.id);
      const tokenParam = new URLSearchParams(signed.download_url.split("?")[1] || "").get("token");
      const blob = await downloadPrivateCvBlobApi(app.id, tokenParam || undefined);
      triggerBlobDownload(blob, app.cv_original_filename || "candidate_cv.pdf");
    } catch {
      setError("Failed to authorize CV download.");
    }
  };

  const handleStatusChange = async (appId: string, nextStatus: string) => {
    setError(null);
    setNotice(null);
    try {
      const updated = await updateApplicationStatusApi(
        appId,
        nextStatus,
        `Updated via Applications workspace to ${nextStatus}`
      );
      setApplications((prev) => prev.map((a) => (a.id === appId ? updated : a)));
      setNotice(`Application ${updated.candidate_name} moved to ${updated.status}.`);
    } catch {
      setError("Failed to update application status.");
    }
  };

  const handleInspectCandidate = async (candidateId: string) => {
    setError(null);
    try {
      const detail = await fetchCandidateDetailApi(candidateId);
      setSelectedCandidate(detail);
    } catch {
      setError("Failed to load candidate application links.");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-primary">
            M2 Candidate Intake &amp; Deduplication
          </p>
          <h1 className="text-xl font-bold text-ink">Applications &amp; Candidates</h1>
          <p className="text-sm text-ink-secondary">
            Review incoming applications, duplicate email/+91 links, and download private CVs securely.
          </p>
        </div>

        <div className="flex gap-2">
          <Button
            size="sm"
            variant={tab === "applications" ? "default" : "outline"}
            onClick={() => setTab("applications")}
          >
            Applications ({applications.length})
          </Button>
          <Button
            size="sm"
            variant={tab === "candidates" ? "default" : "outline"}
            onClick={() => setTab("candidates")}
          >
            Candidates ({candidates.length})
          </Button>
        </div>
      </div>

      {error && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-danger">
          {error}
        </div>
      )}
      {notice && (
        <div role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-700">
          {notice}
        </div>
      )}

      {tab === "applications" ? (
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <CardTitle className="text-base">Company Applications</CardTitle>
                <CardDescription>Scoped to your company tenant and RBAC data scope.</CardDescription>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {["", "applied", "profile_complete", "on_hold", "rejected"].map((st) => (
                  <Button
                    key={st || "all"}
                    size="sm"
                    variant={statusFilter === st ? "default" : "outline"}
                    onClick={() => setStatusFilter(st)}
                  >
                    {st || "All"}
                  </Button>
                ))}
              </div>
            </div>
          </CardHeader>
          <CardContent>
            {loading ? (
              <p className="text-sm text-ink-muted">Loading applications...</p>
            ) : applications.length === 0 ? (
              <p className="text-sm text-ink-muted">No applications found in this view.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[700px] text-left text-xs">
                  <thead>
                    <tr className="border-b border-border text-ink-secondary">
                      <th className="py-2 pr-3 font-semibold">Candidate</th>
                      <th className="py-2 pr-3 font-semibold">Job Opening</th>
                      <th className="py-2 pr-3 font-semibold">Channel &amp; Duplicate</th>
                      <th className="py-2 pr-3 font-semibold">Status</th>
                      <th className="py-2 font-semibold">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {applications.map((app) => (
                      <tr key={app.id} className="align-top">
                        <td className="py-3 pr-3">
                          <Link
                            to={`/app/candidates/${app.candidate_id}`}
                            className="font-semibold text-primary hover:underline"
                          >
                            {app.candidate_name}
                          </Link>
                          <p className="text-ink-secondary">{app.candidate_email}</p>
                          <p className="text-ink-muted">{app.candidate_phone_masked}</p>
                        </td>
                        <td className="py-3 pr-3">
                          <Link
                            to={`/app/jobs/${app.job_id}`}
                            className="font-medium text-primary hover:underline"
                          >
                            {app.job_title}
                          </Link>
                        </td>
                        <td className="space-y-1 py-3 pr-3">
                          <Badge variant="neutral">{app.source_code}</Badge>
                          {typeof app.screening_score === "number" && (
                            <Badge variant={app.screening_score >= 60 ? "success" : "warning"}>
                              AI {app.screening_score}%
                            </Badge>
                          )}
                          {app.fake_cv_flagged && <Badge variant="danger">Flagged CV</Badge>}
                          {app.duplicate_detected && (
                            <div>
                              <Badge variant="warning">Duplicate Linked</Badge>
                              <p className="mt-0.5 text-[11px] text-amber-800">
                                {app.duplicate_match_reason}
                              </p>
                            </div>
                          )}
                        </td>
                        <td className="py-3 pr-3">
                          <Badge variant="primary">{app.status}</Badge>
                        </td>
                        <td className="space-y-1.5 py-3">
                          {app.has_cv && (
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => void handleDownloadCv(app)}
                            >
                              <i className="bi bi-file-earmark-arrow-down" aria-hidden="true" />
                              Download CV
                            </Button>
                          )}
                          {canUpdate && (
                            <div className="flex flex-wrap gap-1.5">
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() => void handleStatusChange(app.id, "profile_complete")}
                              >
                                Verify Profile
                              </Button>
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() => void handleStatusChange(app.id, "on_hold")}
                              >
                                On Hold
                              </Button>
                            </div>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Unique Company Candidates</CardTitle>
              <CardDescription>
                Deduplicated per company by email address and HMAC of normalized +91 mobile.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-2">
              {candidates.map((cand) => (
                <div
                  key={cand.id}
                  className="flex items-center justify-between gap-3 rounded-lg border border-border bg-canvas px-3 py-2.5 text-xs"
                >
                  <div className="min-w-0">
                    <p className="truncate font-semibold text-ink">{cand.full_name}</p>
                    <p className="truncate text-ink-secondary">
                      {cand.email} · {cand.phone_masked || "No mobile"}
                    </p>
                  </div>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => void handleInspectCandidate(cand.id)}
                  >
                    Linked Apps ({cand.applications_count})
                  </Button>
                </div>
              ))}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Candidate Linked Applications</CardTitle>
            </CardHeader>
            <CardContent>
              {!selectedCandidate ? (
                <p className="text-sm text-ink-muted">
                  Select a candidate on the left to inspect linked applications across requisitions.
                </p>
              ) : (
                <div className="space-y-3 text-xs">
                  <div className="rounded-lg border border-primary-border bg-primary-pale/50 p-3">
                    <p className="font-bold text-ink">{selectedCandidate.full_name}</p>
                    <p className="text-ink-secondary">
                      {selectedCandidate.email} · {selectedCandidate.phone_masked}
                    </p>
                  </div>
                  {selectedCandidate.applications.map((item) => (
                    <div
                      key={item.id}
                      className="rounded-lg border border-border bg-canvas p-3"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <Link
                          to={`/app/jobs/${item.job_id}`}
                          className="font-semibold text-primary hover:underline"
                        >
                          {item.job_title}
                        </Link>
                        <Badge variant="primary">{item.status}</Badge>
                      </div>
                      <p className="mt-1 text-ink-secondary">
                        Source: {item.source_code}{" "}
                        {item.duplicate_detected && `· ${item.duplicate_match_reason}`}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
