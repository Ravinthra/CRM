import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { BlurFade } from "@/components/magicui/blur-fade";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  convertClientJobRequestApi,
  fetchHiringClientsApi,
  fetchHrApplicationsQueueApi,
  fetchHrInterviewsApi,
  fetchStaffClientJobRequestsApi,
  fetchStaffSharedCandidatesApi,
  scheduleHrInterviewApi,
  shareCandidateWithClientApi,
  updateSharedCandidateAccessApi,
  type ClientJobRequestRecord,
  type ClientOrganizationRecord,
  type HRApplicationQueueItem,
  type HRInterviewRecord,
  type SharedCandidateRecordItem,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatInrCtc } from "@/lib/utils";

export function HrInterviewsPage() {
  const { hasPermission } = useAuth();
  const canCreateJob = hasPermission("jobs.create");
  const canCreateInterview = hasPermission("interviews.create");
  const canUpdateInterview = hasPermission("interviews.update");

  const [applications, setApplications] = useState<HRApplicationQueueItem[]>([]);
  const [clients, setClients] = useState<ClientOrganizationRecord[]>([]);
  const [jobRequests, setJobRequests] = useState<ClientJobRequestRecord[]>([]);
  const [sharedRecords, setSharedRecords] = useState<SharedCandidateRecordItem[]>([]);
  const [hrInterviews, setHrInterviews] = useState<HRInterviewRecord[]>([]);

  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Share candidate form
  const [shareAppId, setShareAppId] = useState("");
  const [shareClientId, setShareClientId] = useState("");
  const [shareNote, setShareNote] = useState("");
  const [allowRecording, setAllowRecording] = useState(false);
  const [sharing, setSharing] = useState(false);

  // Schedule HR interview form
  const [hrAppId, setHrAppId] = useState("");
  const [hrProvider, setHrProvider] = useState<"microsoft_teams" | "google_meet">(
    "microsoft_teams"
  );
  const [hrDateTime, setHrDateTime] = useState(() => {
    const dt = new Date(Date.now() + 24 * 60 * 60 * 1000);
    return dt.toISOString().slice(0, 16);
  });
  const [hrDuration, setHrDuration] = useState("30");
  const [scheduling, setScheduling] = useState(false);

  const loadWorkspace = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [appsData, reqData, ivData] = await Promise.all([
        fetchHrApplicationsQueueApi(),
        fetchStaffClientJobRequestsApi().catch(() => []),
        fetchHrInterviewsApi(),
      ]);
      setApplications(appsData);
      setJobRequests(reqData);
      setHrInterviews(ivData);

      if (hasPermission("candidates.read")) {
        const [cliData, sharesData] = await Promise.all([
          fetchHiringClientsApi().catch(() => []),
          fetchStaffSharedCandidatesApi().catch(() => []),
        ]);
        setClients(cliData);
        setSharedRecords(sharesData);
        if (cliData.length > 0) {
          setShareClientId((prev) => prev || cliData[0].id);
        }
      }
      if (appsData.length > 0) {
        setShareAppId((prev) => prev || appsData[0].application_id);
        setHrAppId((prev) => prev || appsData[0].application_id);
      }
    } catch {
      setError("Unable to load Client Review & HR Decision workspace.");
    } finally {
      setLoading(false);
    }
  }, [hasPermission]);

  useEffect(() => {
    void loadWorkspace();
  }, [loadWorkspace]);

  const handleConvertRequest = async (requestId: string) => {
    setError(null);
    setNotice(null);
    try {
      const res = await convertClientJobRequestApi(requestId, {});
      setJobRequests((prev) =>
        prev.map((item) => (item.id === requestId ? res.job_request : item))
      );
      setNotice(
        `Converted client request to agency job "${res.job.title}" (${res.job.status}).`
      );
    } catch {
      setError("Unable to convert client job request.");
    }
  };

  const handleShareCandidate = async (e: FormEvent) => {
    e.preventDefault();
    if (!shareAppId) {
      setError("Select an application to share with the Client.");
      return;
    }
    setSharing(true);
    setError(null);
    setNotice(null);
    try {
      const created = await shareCandidateWithClientApi({
        application_id: shareAppId,
        client_id: shareClientId || null,
        share_note: shareNote.trim(),
        allow_recording_access: allowRecording,
      });
      setShareNote("");
      setAllowRecording(false);
      setNotice(
        `Shared "${created.candidate_name}" with Client Portal (${
          created.allow_recording_access ? "recordings allowed" : "recordings restricted"
        }).`
      );
      await loadWorkspace();
    } catch {
      setError("Unable to share candidate with client.");
    } finally {
      setSharing(false);
    }
  };

  const handleToggleRecordingAccess = async (share: SharedCandidateRecordItem) => {
    setError(null);
    setNotice(null);
    try {
      const updated = await updateSharedCandidateAccessApi(share.id, {
        allow_recording_access: !share.allow_recording_access,
      });
      setSharedRecords((prev) => prev.map((row) => (row.id === share.id ? updated : row)));
      setNotice(
        `Updated recording access for ${updated.candidate_name}: ${
          updated.allow_recording_access ? "Enabled" : "Restricted"
        }.`
      );
    } catch {
      setError("Unable to update client recording access.");
    }
  };

  const handleScheduleHrInterview = async (e: FormEvent) => {
    e.preventDefault();
    if (!hrAppId || !hrDateTime) {
      setError("Select an application and date/time to schedule HR Interview.");
      return;
    }
    setScheduling(true);
    setError(null);
    setNotice(null);
    try {
      const isoStart = new Date(hrDateTime).toISOString();
      const created = await scheduleHrInterviewApi({
        application_id: hrAppId,
        scheduled_start_at: isoStart,
        duration_minutes: Number(hrDuration) || 30,
        meeting_provider: hrProvider,
      });
      setNotice(
        `HR Interview scheduled for ${created.candidate_name} (${created.meeting_provider}).`
      );
      await loadWorkspace();
    } catch {
      setError("Unable to schedule HR interview.");
    } finally {
      setScheduling(false);
    }
  };

  return (
    <div className="space-y-6">
      <BlurFade delay={0.04}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-ink">
              Client Review, Hire Confidence &amp; HR Decisions
            </h1>
            <p className="text-sm text-ink-secondary">
              Convert agency client requests, explicitly share shortlisted candidates, schedule
              Teams/Meet HR interviews, and inspect Hire Confidence dossiers.
            </p>
          </div>
          <Badge variant="primary">M7 Stage 12–13</Badge>
        </div>
      </BlurFade>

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

      {/* Row 1: Action Forms (gated by RBAC permissions) */}
      {(canCreateInterview || canCreateJob) && (
        <div className="grid gap-6 lg:grid-cols-2">
          {canCreateInterview && (
            <Card>
              <CardHeader>
                <CardTitle>Share Shortlisted Candidate with Client</CardTitle>
                <CardDescription>
                  Clients see ONLY explicitly shared candidates. Recording access defaults off.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form className="space-y-3" onSubmit={handleShareCandidate}>
                  <div>
                    <Label htmlFor="share-application-select">Candidate Application</Label>
                    <select
                      id="share-application-select"
                      value={shareAppId}
                      onChange={(e) => setShareAppId(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 text-sm text-ink"
                    >
                      <option value="">Select application...</option>
                      {applications.map((app) => (
                        <option key={app.application_id} value={app.application_id}>
                          {app.candidate_name} — {app.job_title} ({app.status})
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <Label htmlFor="share-client-select">Client Organization</Label>
                    <select
                      id="share-client-select"
                      value={shareClientId}
                      onChange={(e) => setShareClientId(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 text-sm text-ink"
                    >
                      {clients.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.name}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <Label htmlFor="share-note-input">Recruiter Shortlist Note</Label>
                    <Input
                      id="share-note-input"
                      value={shareNote}
                      onChange={(e) => setShareNote(e.target.value)}
                      placeholder="Key strengths across AI Round 1 & Round 2..."
                    />
                  </div>
                  <label className="flex items-center gap-2 text-xs text-ink-secondary">
                    <input
                      type="checkbox"
                      checked={allowRecording}
                      onChange={(e) => setAllowRecording(e.target.checked)}
                    />
                    Allow Client Portal access to consented interview recording &amp; transcript
                  </label>
                  <Button type="submit" disabled={sharing || applications.length === 0}>
                    {sharing ? "Sharing..." : "Share with Client Portal"}
                  </Button>
                </form>
              </CardContent>
            </Card>
          )}

          {canCreateInterview && (
            <Card>
              <CardHeader>
                <CardTitle>Schedule Final HR Interview</CardTitle>
                <CardDescription>
                  Generate Teams / Google Meet link via calendar sync adapter (honest mock/live status).
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form className="space-y-3" onSubmit={handleScheduleHrInterview}>
                  <div>
                    <Label htmlFor="hr-app-select">Candidate Application</Label>
                    <select
                      id="hr-app-select"
                      value={hrAppId}
                      onChange={(e) => setHrAppId(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 text-sm text-ink"
                    >
                      <option value="">Select application...</option>
                      {applications.map((app) => (
                        <option key={app.application_id} value={app.application_id}>
                          {app.candidate_name} — {app.job_title} ({app.status})
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="grid gap-3 sm:grid-cols-3">
                    <div>
                      <Label htmlFor="hr-provider-select">Meeting Provider</Label>
                      <select
                        id="hr-provider-select"
                        value={hrProvider}
                        onChange={(e) =>
                          setHrProvider(e.target.value as "microsoft_teams" | "google_meet")
                        }
                        className="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 text-sm text-ink"
                      >
                        <option value="microsoft_teams">Microsoft Teams</option>
                        <option value="google_meet">Google Meet</option>
                      </select>
                    </div>
                    <div>
                      <Label htmlFor="hr-start-input">Interview Date &amp; Time</Label>
                      <Input
                        id="hr-start-input"
                        type="datetime-local"
                        value={hrDateTime}
                        onChange={(e) => setHrDateTime(e.target.value)}
                      />
                    </div>
                    <div>
                      <Label htmlFor="hr-duration-input">Duration (min)</Label>
                      <Input
                        id="hr-duration-input"
                        type="number"
                        min={15}
                        max={120}
                        value={hrDuration}
                        onChange={(e) => setHrDuration(e.target.value)}
                      />
                    </div>
                  </div>
                  <Button type="submit" disabled={scheduling || applications.length === 0}>
                    {scheduling ? "Scheduling..." : "Schedule HR Interview"}
                  </Button>
                </form>
              </CardContent>
            </Card>
          )}
        </div>
      )}

      {/* Row 2: Client Job Requests Queue */}
      <Card>
        <CardHeader>
          <CardTitle>Client Job Requests ({jobRequests.length})</CardTitle>
          <CardDescription>
            Incoming client mandates ready for recruiter conversion into pending agency jobs.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {jobRequests.length === 0 ? (
            <p className="text-xs text-ink-muted">No pending or historical client job requests.</p>
          ) : (
            jobRequests.map((req) => (
              <div
                key={req.id}
                className="flex flex-col justify-between gap-3 rounded-lg border border-border bg-canvas p-3.5 text-xs sm:flex-row sm:items-center"
              >
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-bold text-ink">{req.title}</span>
                    <Badge variant={req.status === "converted" ? "success" : "warning"}>
                      {req.status}
                    </Badge>
                  </div>
                  <p className="text-ink-secondary">
                    Client: {req.client_name || "Agency Client"} · {req.location} ·{" "}
                    {formatInrCtc(req.salary_min_inr, req.salary_max_inr)}
                  </p>
                </div>
                {canCreateJob && req.status === "submitted" && (
                  <Button size="sm" onClick={() => void handleConvertRequest(req.id)}>
                    Convert to Agency Job
                  </Button>
                )}
              </div>
            ))
          )}
        </CardContent>
      </Card>

      {/* Row 3: Applications Queue for Hire Confidence & HR Decision */}
      <Card>
        <CardHeader>
          <CardTitle>Candidate Evaluation &amp; HR Decision Pipeline ({applications.length})</CardTitle>
          <CardDescription>
            Open any dossier to review cross-round scores, generate AI Hire Confidence, and save
            final HR Manager decision.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <p className="text-xs text-ink-muted">Loading candidate pipeline...</p>
          ) : applications.length === 0 ? (
            <p className="text-xs text-ink-muted">
              No scoped applications available in your current workspace view.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[720px] border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-border text-ink-muted">
                    <th className="py-2.5 pr-3 font-semibold">Candidate</th>
                    <th className="py-2.5 pr-3 font-semibold">Job</th>
                    <th className="py-2.5 pr-3 font-semibold">Stage Scores</th>
                    <th className="py-2.5 pr-3 font-semibold">Client</th>
                    <th className="py-2.5 pr-3 font-semibold">Confidence</th>
                    <th className="py-2.5 pr-3 font-semibold">Status</th>
                    <th className="py-2.5 font-semibold text-right">Dossier</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {applications.map((item) => (
                    <tr key={item.application_id} className="hover:bg-primary-pale/30">
                      <td className="py-3 pr-3 font-semibold text-ink">
                        <div>{item.candidate_name}</div>
                        <div className="text-[11px] font-normal text-ink-muted">
                          {item.candidate_role || "Applicant"}
                        </div>
                      </td>
                      <td className="py-3 pr-3 text-ink-secondary">{item.job_title}</td>
                      <td className="py-3 pr-3 text-ink-secondary">
                        S:{item.screening_score ?? "—"} · R1:{item.round1_score ?? "—"} · R2:
                        {item.round2_score ?? "—"}
                      </td>
                      <td className="py-3 pr-3">
                        <Badge variant={item.client_share_status === "approved" ? "success" : "neutral"}>
                          {item.client_share_status || "not shared"}
                        </Badge>
                      </td>
                      <td className="py-3 pr-3 font-semibold text-primary">
                        {item.confidence_score !== null ? `${item.confidence_score}%` : "Pending"}
                      </td>
                      <td className="py-3 pr-3">
                        <Badge
                          variant={
                            item.status === "selected"
                              ? "success"
                              : item.status === "rejected"
                                ? "danger"
                                : "primary"
                          }
                        >
                          {item.status}
                        </Badge>
                      </td>
                      <td className="py-3 text-right">
                        <Button size="sm" variant="outline" asChild>
                          <Link to={`/app/hr-interviews/${item.application_id}`}>
                            Open HR Dossier
                          </Link>
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Row 4: Shared Records & Scheduled HR Interviews */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card className="min-w-0">
          <CardHeader>
            <CardTitle>Explicitly Shared Candidates ({sharedRecords.length})</CardTitle>
            <CardDescription>
              Control optional recording access per shared record (audited).
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-2.5">
            {sharedRecords.length === 0 ? (
              <p className="text-xs text-ink-muted">No candidates shared with clients yet.</p>
            ) : (
              sharedRecords.map((sh) => (
                <div
                  key={sh.id}
                  className="flex items-center justify-between gap-2 rounded-lg border border-border bg-canvas p-3 text-xs"
                >
                  <div>
                    <p className="font-semibold text-ink">
                      {sh.candidate_name} · <Badge variant="primary">{sh.status}</Badge>
                    </p>
                    <p className="text-ink-muted">
                      Client: {sh.client_name} · Recordings:{" "}
                      {sh.allow_recording_access ? "Allowed" : "Restricted"}
                    </p>
                  </div>
                  {canUpdateInterview && (
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => void handleToggleRecordingAccess(sh)}
                    >
                      {sh.allow_recording_access ? "Revoke Recording" : "Allow Recording"}
                    </Button>
                  )}
                </div>
              ))
            )}
          </CardContent>
        </Card>

        <Card className="min-w-0">
          <CardHeader>
            <CardTitle>Scheduled HR Final Interviews ({hrInterviews.length})</CardTitle>
            <CardDescription>Teams and Google Meet HR evaluation schedule.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2.5">
            {hrInterviews.length === 0 ? (
              <p className="text-xs text-ink-muted">No HR interviews scheduled yet.</p>
            ) : (
              hrInterviews.map((iv) => (
                <div
                  key={iv.id}
                  className="rounded-lg border border-border bg-canvas p-3 text-xs space-y-1"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-ink">{iv.candidate_name}</span>
                    <Badge
                      variant={
                        iv.final_decision === "selected"
                          ? "success"
                          : iv.final_decision === "rejected"
                            ? "danger"
                            : "primary"
                      }
                    >
                      {iv.final_decision}
                    </Badge>
                  </div>
                  <p className="text-ink-secondary">
                    {iv.job_title} · {new Date(iv.scheduled_start_at).toLocaleString()} · Sync:{" "}
                    {iv.calendar_sync_mode}
                  </p>
                  <p className="break-all text-primary">{iv.meeting_link}</p>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
