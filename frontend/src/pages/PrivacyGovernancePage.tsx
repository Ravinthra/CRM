import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { BlurFade } from "@/components/magicui/blur-fade";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  fetchPrivacyStatusApi,
  triggerRetentionPurgeApi,
  type PrivacyStatusResponse,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

export function PrivacyGovernancePage() {
  const { hasPermission } = useAuth();
  const canPurge = hasPermission("users_roles_settings.update");

  const [statusData, setStatusData] = useState<PrivacyStatusResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [purging, setPurging] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadPrivacyStatus = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchPrivacyStatusApi();
      setStatusData(data);
    } catch {
      setError("Failed to load DPDP privacy and media retention status.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadPrivacyStatus();
  }, [loadPrivacyStatus]);

  const handleRunRetentionPurge = async () => {
    setPurging(true);
    setError(null);
    setNotice(null);
    try {
      const run = await triggerRetentionPurgeApi();
      setNotice(
        `Retention purge finished (${run.retention_days_used}d window): ${run.recordings_purged} recordings, ${run.proctoring_clips_purged} proctoring clips, and ${run.id_photos_purged} ID photos purged (${run.bytes_freed} bytes freed).`
      );
      await loadPrivacyStatus();
    } catch {
      setError("Unable to execute retention media purge.");
    } finally {
      setPurging(false);
    }
  };

  return (
    <div className="space-y-6">
      <section className="flex flex-col justify-between gap-4 rounded-xl border border-primary-border bg-surface p-5 shadow-card sm:flex-row sm:items-center">
        <div>
          <h1 className="text-xl font-bold text-ink">
            DPDP Act 2023 Privacy &amp; Retention Governance
          </h1>
          <p className="mt-1 text-xs text-ink-secondary">
            Automatically purges aged Round 1 recordings, proctoring clips, and ID photos past the
            configured retention window while keeping numerical scorecards and transcripts.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" asChild>
            <Link to="/app/settings">Edit Retention Window</Link>
          </Button>
          {canPurge && (
            <Button
              type="button"
              size="sm"
              disabled={purging}
              onClick={() => void handleRunRetentionPurge()}
            >
              {purging ? "Purging..." : "Run Retention Media Purge"}
            </Button>
          )}
        </div>
      </section>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-danger"
        >
          {error}
        </div>
      )}
      {notice && (
        <div
          role="status"
          className="rounded-lg border border-primary-border bg-primary-pale p-3 text-xs text-primary-deep"
        >
          {notice}
        </div>
      )}

      {loading && !statusData ? (
        <Card>
          <CardContent className="p-6 text-sm text-ink-muted">
            Loading retention schedule and erasure ledger...
          </CardContent>
        </Card>
      ) : (
        statusData && (
          <>
            <BlurFade delay={0.03}>
              <section className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Active Retention Window</CardDescription>
                    <CardTitle className="text-2xl text-primary">
                      {statusData.recording_retention_days} Days
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-ink-secondary">
                    Default per brief: 90 days. Editable in Company Settings.
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Recorded Retention Runs</CardDescription>
                    <CardTitle className="text-2xl text-primary">
                      {statusData.retention_runs.length}
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-ink-secondary">
                    Manual and scheduled Celery runs (<code>privacy.purge_expired_recordings</code>
                    ).
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>DPDP Erasure Requests</CardDescription>
                    <CardTitle className="text-2xl text-primary">
                      {statusData.deletion_requests.length}
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-ink-secondary">
                    Self-service candidate deletions stored as irreversible SHA-256 audit hashes.
                  </CardContent>
                </Card>
              </section>
            </BlurFade>

            <Card>
              <CardHeader>
                <CardTitle className="text-base">Media Retention Purge Runs</CardTitle>
                <CardDescription>
                  Raw media files removed beyond retention threshold; candidate scores and analytics
                  records stay intact.
                </CardDescription>
              </CardHeader>
              <CardContent className="overflow-x-auto">
                {statusData.retention_runs.length === 0 ? (
                  <p className="text-xs text-ink-muted">No retention purge runs recorded yet.</p>
                ) : (
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-border text-ink-secondary">
                        <th className="py-2 pr-3 font-semibold">Executed At</th>
                        <th className="py-2 pr-3 font-semibold">Window</th>
                        <th className="py-2 pr-3 font-semibold">Recordings</th>
                        <th className="py-2 pr-3 font-semibold">Proctoring Clips</th>
                        <th className="py-2 pr-3 font-semibold">ID Photos</th>
                        <th className="py-2 pr-3 font-semibold">Bytes Freed</th>
                        <th className="py-2 font-semibold">Triggered By</th>
                      </tr>
                    </thead>
                    <tbody>
                      {statusData.retention_runs.map((run) => (
                        <tr key={run.id} className="border-b border-border last:border-0">
                          <td className="py-2 pr-3 whitespace-nowrap">
                            {new Date(run.created_at).toLocaleString()}
                          </td>
                          <td className="py-2 pr-3">{run.retention_days_used}d</td>
                          <td className="py-2 pr-3">{run.recordings_purged}</td>
                          <td className="py-2 pr-3">{run.proctoring_clips_purged}</td>
                          <td className="py-2 pr-3">{run.id_photos_purged}</td>
                          <td className="py-2 pr-3 font-medium text-primary">{run.bytes_freed}</td>
                          <td className="py-2 text-ink-secondary">
                            {run.triggered_by_name || "Celery Retention Job"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="text-base">
                  Anonymized Candidate Data Deletion Ledger
                </CardTitle>
                <CardDescription>
                  Candidate email is stored strictly as a one-way SHA-256 hash post-erasure.
                </CardDescription>
              </CardHeader>
              <CardContent className="overflow-x-auto">
                {statusData.deletion_requests.length === 0 ? (
                  <p className="text-xs text-ink-muted">
                    No candidate DPDP erasure requests processed yet.
                  </p>
                ) : (
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-border text-ink-secondary">
                        <th className="py-2 pr-3 font-semibold">Candidate Ref</th>
                        <th className="py-2 pr-3 font-semibold">Email SHA-256 Hash</th>
                        <th className="py-2 pr-3 font-semibold">Reason</th>
                        <th className="py-2 pr-3 font-semibold">Files Removed</th>
                        <th className="py-2 pr-3 font-semibold">Status</th>
                        <th className="py-2 font-semibold">Completed At</th>
                      </tr>
                    </thead>
                    <tbody>
                      {statusData.deletion_requests.map((req) => (
                        <tr key={req.id} className="border-b border-border last:border-0">
                          <td className="py-2 pr-3 font-mono text-[11px]">
                            {req.candidate_id_ref}
                          </td>
                          <td className="py-2 pr-3 font-mono text-[11px] text-ink-secondary">
                            {req.candidate_email_hash.slice(0, 20)}...
                          </td>
                          <td className="py-2 pr-3">{req.reason}</td>
                          <td className="py-2 pr-3">{req.files_removed_count}</td>
                          <td className="py-2 pr-3">
                            <Badge variant={req.status === "completed" ? "success" : "warning"}>
                              {req.status}
                            </Badge>
                          </td>
                          <td className="py-2 whitespace-nowrap text-ink-secondary">
                            {req.completed_at
                              ? new Date(req.completed_at).toLocaleString()
                              : "Pending"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </CardContent>
            </Card>
          </>
        )
      )}
    </div>
  );
}
