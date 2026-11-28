import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  approveJobApi,
  bulkUploadJobCvsApi,
  downloadPrivateCvBlobApi,
  fetchJobApplicationsApi,
  fetchJobDetailApi,
  ingestApplicationEmailApi,
  issueCvDownloadLinkApi,
  screenApplicationApi,
  screenJobBatchApi,
  submitJobForApprovalApi,
  submitReferralApplicationApi,
  updateApplicationStatusApi,
  updateJobStatusApi,
  type ApplicationRecord,
  type BulkUploadResultResponse,
  type EmailIngestionRecord,
  type JobRecord,
  type JobStatusValue,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatInrCtc, triggerBlobDownload } from "@/lib/utils";

export function JobDetailPage() {
  const { jobId = "" } = useParams();
  const { user, hasPermission } = useAuth();
  const canUpdateJob = hasPermission("jobs.update");
  const canApproveJob = hasPermission("jobs.approve");
  const canCreateCandidate = hasPermission("candidates.create");
  const canUpdateCandidate = hasPermission("candidates.update");
  const companySlug = user?.company?.slug || "";

  const [job, setJob] = useState<JobRecord | null>(null);
  const [applications, setApplications] = useState<ApplicationRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  // Lifecycle reason
  const [jobReason, setJobReason] = useState("");

  // Referral state
  const [refName, setRefName] = useState("");
  const [refEmail, setRefEmail] = useState("");
  const [refPhone, setRefPhone] = useState("");
  const [refBy, setRefBy] = useState("");
  const [refNotes, setRefNotes] = useState("");
  const [refCv, setRefCv] = useState<File | null>(null);
  const [refBusy, setRefBusy] = useState(false);

  // Bulk upload state
  const [bulkFiles, setBulkFiles] = useState<FileList | null>(null);
  const [bulkResult, setBulkResult] = useState<BulkUploadResultResponse | null>(null);
  const [bulkBusy, setBulkBusy] = useState(false);

  // Email ingest test state
  const [ingMessageId, setIngMessageId] = useState("");
  const [ingSenderEmail, setIngSenderEmail] = useState("");
  const [ingSenderName, setIngSenderName] = useState("");
  const [ingPhone, setIngPhone] = useState("");
  const [ingResult, setIngResult] = useState<EmailIngestionRecord | null>(null);

  const [intakeTab, setIntakeTab] = useState<"referral" | "bulk" | "email">("referral");

  const loadData = useCallback(async () => {
    if (!jobId) return;
    setLoading(true);
    setError(null);
    try {
      const [jobData, appsData] = await Promise.all([
        fetchJobDetailApi(jobId),
        hasPermission("candidates.read") ? fetchJobApplicationsApi(jobId) : Promise.resolve([]),
      ]);
      setJob(jobData);
      setApplications(appsData);
    } catch {
      setError("Failed to load job requisition or you lack access scope for this job.");
    } finally {
      setLoading(false);
    }
  }, [jobId, hasPermission]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleLifecycle = async (action: "submit" | "approve" | JobStatusValue) => {
    if (!job) return;
    setError(null);
    setStatusMsg(null);
    try {
      let updated: JobRecord;
      if (action === "submit") {
        updated = await submitJobForApprovalApi(job.id, jobReason || "Submitted for approval");
      } else if (action === "approve") {
        updated = await approveJobApi(job.id, jobReason || "Approved & published");
      } else {
        updated = await updateJobStatusApi(job.id, action, jobReason || `Updated to ${action}`);
      }
      setJob(updated);
      setJobReason("");
      setStatusMsg(`Job transitioned to ${updated.status}.`);
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail ||
        "Transition failed.";
      setError(typeof detail === "string" ? detail : JSON.stringify(detail));
    }
  };

  const handleReferralSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!job) return;
    setRefBusy(true);
    setError(null);
    setStatusMsg(null);
    try {
      const fd = new FormData();
      fd.append("full_name", refName.trim());
      fd.append("email", refEmail.trim());
      fd.append("phone", refPhone.trim());
      if (refBy.trim()) fd.append("referral_name", refBy.trim());
      if (refNotes.trim()) fd.append("notes", refNotes.trim());
      if (refCv) fd.append("cv_file", refCv);
      const created = await submitReferralApplicationApi(job.id, fd);
      setApplications((prev) => [created, ...prev]);
      setRefName("");
      setRefEmail("");
      setRefPhone("");
      setRefNotes("");
      setRefCv(null);
      setStatusMsg(
        `Referral recorded for ${created.candidate_name}${
          created.duplicate_detected ? ` (${created.duplicate_match_reason})` : ""
        }.`
      );
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail ||
        "Could not create referral application.";
      setError(typeof detail === "string" ? detail : JSON.stringify(detail));
    } finally {
      setRefBusy(false);
    }
  };

  const handleBulkUpload = async (e: FormEvent) => {
    e.preventDefault();
    if (!job || !bulkFiles || bulkFiles.length === 0) return;
    setBulkBusy(true);
    setError(null);
    try {
      const fd = new FormData();
      Array.from(bulkFiles).forEach((file) => fd.append("files", file));
      const res = await bulkUploadJobCvsApi(job.id, fd);
      setBulkResult(res);
      const refreshedApps = await fetchJobApplicationsApi(job.id);
      setApplications(refreshedApps);
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail ||
        "Bulk CV upload failed.";
      setError(typeof detail === "string" ? detail : JSON.stringify(detail));
    } finally {
      setBulkBusy(false);
    }
  };

  const handleEmailIngest = async (e: FormEvent) => {
    e.preventDefault();
    if (!job) return;
    setError(null);
    try {
      const res = await ingestApplicationEmailApi({
        message_id: ingMessageId.trim(),
        sender_email: ingSenderEmail.trim(),
        sender_name: ingSenderName.trim(),
        subject: `Application for [job:${job.slug}]`,
        phone: ingPhone.trim(),
        job_slug: job.slug,
      });
      setIngResult(res);
      const refreshedApps = await fetchJobApplicationsApi(job.id);
      setApplications(refreshedApps);
    } catch {
      setError("Email ingestion call failed.");
    }
  };

  const handleCvDownload = async (app: ApplicationRecord) => {
    setError(null);
    try {
      const linkInfo = await issueCvDownloadLinkApi(app.id);
      const tokenParam = new URLSearchParams(linkInfo.download_url.split("?")[1] || "").get(
        "token"
      );
      const blob = await downloadPrivateCvBlobApi(app.id, tokenParam || undefined);
      triggerBlobDownload(blob, app.cv_original_filename || "candidate_cv.pdf");
    } catch {
      setError("Unable to download private CV file.");
    }
  };

  const handleApplicationStatus = async (appId: string, toStatus: string) => {
    setError(null);
    try {
      const updated = await updateApplicationStatusApi(
        appId,
        toStatus,
        `Updated from job view to ${toStatus}`
      );
      setApplications((prev) => prev.map((a) => (a.id === appId ? updated : a)));
      setStatusMsg(`Application updated to ${updated.status}.`);
    } catch {
      setError("Unable to update application status.");
    }
  };

  const handleScreenApplication = async (appId: string) => {
    setError(null);
    setStatusMsg(null);
    try {
      const scr = await screenApplicationApi(appId);
      const refreshed = await fetchJobApplicationsApi(jobId);
      setApplications(refreshed);
      setStatusMsg(`Screened application -> ${scr.match_score}% (${scr.recommended_outcome}).`);
    } catch {
      setError("Failed to screen CV with AI Gateway.");
    }
  };

  const handleScreenAll = async () => {
    if (!job) return;
    setError(null);
    setStatusMsg(null);
    try {
      const results = await screenJobBatchApi(job.id);
      const refreshed = await fetchJobApplicationsApi(job.id);
      setApplications(refreshed);
      setStatusMsg(`AI screening completed for ${results.length} application(s).`);
    } catch {
      setError("Failed to run batch AI screening.");
    }
  };

  if (loading) {
    return <p className="text-sm text-ink-muted">Loading job requisition...</p>;
  }

  if (!job) {
    return (
      <div className="space-y-4">
        {error && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-danger">
            {error}
          </div>
        )}
        <Button variant="outline" size="sm" asChild>
          <Link to="/app/jobs">Back to Jobs</Link>
        </Button>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <Link to="/app/jobs" className="text-xs font-medium text-primary hover:underline">
            <i className="bi bi-arrow-left mr-1" aria-hidden="true" />
            All Jobs
          </Link>
          <div className="mt-1 flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold text-ink">{job.title}</h1>
            <Badge variant={job.status === "open" ? "success" : "primary"}>{job.status}</Badge>
            {job.is_agency_job && <Badge variant="primary">Agency Job</Badge>}
          </div>
          <p className="text-xs text-ink-secondary">
            {job.department || "General"} · {job.location} ·{" "}
            {formatInrCtc(job.salary_min_inr, job.salary_max_inr)}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {hasPermission("screening.read") && (
            <Button variant="outline" size="sm" asChild>
              <Link to={`/app/jobs/${job.id}/screening`}>
                <i className="bi bi-cpu" aria-hidden="true" />
                AI Screening Board
              </Link>
            </Button>
          )}
          {canCreateCandidate && applications.length > 0 && (
            <Button size="sm" onClick={() => void handleScreenAll()}>
              Screen All CVs
            </Button>
          )}
          {job.status === "open" && job.publish_to_career_page && companySlug && (
            <Button variant="outline" size="sm" asChild>
              <Link to={`/careers/${companySlug}/jobs/${job.slug}`}>
                View Career Posting <i className="bi bi-box-arrow-up-right ml-1" />
              </Link>
            </Button>
          )}
        </div>
      </div>

      {error && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-danger">
          {error}
        </div>
      )}
      {statusMsg && (
        <div role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-700">
          {statusMsg}
        </div>
      )}

      {(canUpdateJob || canApproveJob) && (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">Lifecycle &amp; Approval Controls</CardTitle>
            <CardDescription>Every transition writes to immutable job status history.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
              <Input
                value={jobReason}
                onChange={(e) => setJobReason(e.target.value)}
                placeholder="Optional audit reason for transition"
                className="sm:max-w-sm"
              />
              <div className="flex flex-wrap gap-2">
                {job.status === "draft" && canUpdateJob && (
                  <Button size="sm" onClick={() => void handleLifecycle("submit")}>
                    Submit for Approval
                  </Button>
                )}
                {job.status === "pending_approval" && canApproveJob && (
                  <Button size="sm" onClick={() => void handleLifecycle("approve")}>
                    Approve &amp; Publish
                  </Button>
                )}
                {job.status === "open" && canUpdateJob && (
                  <>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => void handleLifecycle("on_hold")}
                    >
                      Put On Hold
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => void handleLifecycle("closed_filled")}
                    >
                      Close (Filled)
                    </Button>
                  </>
                )}
                {job.status === "on_hold" && canUpdateJob && (
                  <Button size="sm" onClick={() => void handleLifecycle("open")}>
                    Reopen
                  </Button>
                )}
              </div>
            </div>
          </CardContent>
        </Card>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Configured Interview Rounds</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            {job.rounds.map((r) => (
              <div
                key={r.id}
                className="flex items-center justify-between rounded border border-border bg-canvas px-3 py-2"
              >
                <span className="font-medium text-ink">
                  Round {r.round_number}: {r.name}
                </span>
                <span className="text-ink-secondary">
                  Pass &ge; {r.pass_mark}% · {r.duration_minutes}m
                </span>
              </div>
            ))}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Status History Audit Trail</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            {job.status_history.map((h) => (
              <div
                key={h.id}
                className="rounded border border-border bg-canvas px-3 py-2"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-ink">
                    {h.from_status || "new"} &rarr; {h.to_status}
                  </span>
                  <span className="text-ink-muted">{h.changed_by_email || "system"}</span>
                </div>
                {h.reason && <p className="mt-1 text-ink-secondary">{h.reason}</p>}
              </div>
            ))}
          </CardContent>
        </Card>
      </div>

      {canCreateCandidate && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Staff Candidate Intake &amp; Bulk CV Upload</CardTitle>
            <CardDescription>
              Submit referrals, bulk-upload CVs, or simulate application email ingestion with +91 and
              email duplicate detection.
            </CardDescription>
            <div className="flex flex-wrap gap-2 pt-2">
              <Button
                size="sm"
                variant={intakeTab === "referral" ? "default" : "outline"}
                onClick={() => setIntakeTab("referral")}
              >
                Referral Form
              </Button>
              <Button
                size="sm"
                variant={intakeTab === "bulk" ? "default" : "outline"}
                onClick={() => setIntakeTab("bulk")}
              >
                Bulk CV Upload
              </Button>
              <Button
                size="sm"
                variant={intakeTab === "email" ? "default" : "outline"}
                onClick={() => setIntakeTab("email")}
              >
                Email Ingestion
              </Button>
            </div>
          </CardHeader>
          <CardContent>
            {intakeTab === "referral" && (
              <form onSubmit={(e) => void handleReferralSubmit(e)} className="space-y-3">
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                  <div className="space-y-1">
                    <Label htmlFor="ref-name">Candidate Name</Label>
                    <Input
                      id="ref-name"
                      required
                      value={refName}
                      onChange={(e) => setRefName(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="ref-email">Candidate Email</Label>
                    <Input
                      id="ref-email"
                      type="email"
                      required
                      value={refEmail}
                      onChange={(e) => setRefEmail(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="ref-phone">Indian Mobile (+91)</Label>
                    <Input
                      id="ref-phone"
                      required
                      placeholder="9876543210"
                      value={refPhone}
                      onChange={(e) => setRefPhone(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="ref-by">Referred By</Label>
                    <Input
                      id="ref-by"
                      placeholder={user?.full_name || "Employee Name"}
                      value={refBy}
                      onChange={(e) => setRefBy(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1 sm:col-span-2">
                    <Label htmlFor="ref-cv">CV File (.pdf / .docx / .doc)</Label>
                    <Input
                      id="ref-cv"
                      type="file"
                      accept=".pdf,.doc,.docx"
                      onChange={(e) => setRefCv(e.target.files?.[0] || null)}
                    />
                  </div>
                </div>
                <Textarea
                  rows={2}
                  placeholder="Referral notes..."
                  value={refNotes}
                  onChange={(e) => setRefNotes(e.target.value)}
                />
                <Button size="sm" type="submit" disabled={refBusy}>
                  {refBusy ? "Submitting..." : "Submit Referral"}
                </Button>
              </form>
            )}

            {intakeTab === "bulk" && (
              <form onSubmit={(e) => void handleBulkUpload(e)} className="space-y-3">
                <div className="space-y-1.5">
                  <Label htmlFor="bulk-files">Select Multiple CV Files (.pdf / .docx)</Label>
                  <Input
                    id="bulk-files"
                    type="file"
                    multiple
                    accept=".pdf,.doc,.docx"
                    onChange={(e) => setBulkFiles(e.target.files)}
                  />
                </div>
                <Button size="sm" type="submit" disabled={bulkBusy || !bulkFiles?.length}>
                  {bulkBusy ? "Uploading..." : "Process Bulk Upload"}
                </Button>
                {bulkResult && (
                  <div className="rounded-lg border border-primary-border bg-primary-pale/50 p-3 text-xs">
                    Created: <strong>{bulkResult.created_count}</strong> · Duplicate Linked:{" "}
                    <strong>{bulkResult.duplicate_linked_count}</strong> · Skipped:{" "}
                    <strong>{bulkResult.skipped_count}</strong>
                  </div>
                )}
              </form>
            )}

            {intakeTab === "email" && (
              <form onSubmit={(e) => void handleEmailIngest(e)} className="space-y-3">
                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="space-y-1">
                    <Label htmlFor="ing-msg-id">Message-ID</Label>
                    <Input
                      id="ing-msg-id"
                      required
                      placeholder="<msg-100@mail.example.test>"
                      value={ingMessageId}
                      onChange={(e) => setIngMessageId(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="ing-email">Sender Email</Label>
                    <Input
                      id="ing-email"
                      type="email"
                      required
                      value={ingSenderEmail}
                      onChange={(e) => setIngSenderEmail(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="ing-name">Sender Name</Label>
                    <Input
                      id="ing-name"
                      value={ingSenderName}
                      onChange={(e) => setIngSenderName(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="ing-phone">Mobile (+91)</Label>
                    <Input
                      id="ing-phone"
                      value={ingPhone}
                      onChange={(e) => setIngPhone(e.target.value)}
                    />
                  </div>
                </div>
                <Button size="sm" type="submit">
                  Ingest Application Email
                </Button>
                {ingResult && (
                  <p className="text-xs text-ink-secondary">
                    Result: <strong>{ingResult.status}</strong>{" "}
                    {ingResult.error_message && `(${ingResult.error_message})`}
                  </p>
                )}
              </form>
            )}
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">
            Applications ({applications.length})
          </CardTitle>
          <CardDescription>
            Duplicate candidates matching existing email or normalized +91 mobile are flagged below.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {applications.length === 0 ? (
            <p className="text-sm text-ink-muted">No applications submitted for this job yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[680px] text-left text-xs">
                <thead>
                  <tr className="border-b border-border text-ink-secondary">
                    <th className="py-2 pr-3 font-semibold">Candidate</th>
                    <th className="py-2 pr-3 font-semibold">Source</th>
                    <th className="py-2 pr-3 font-semibold">Status</th>
                    <th className="py-2 pr-3 font-semibold">CV &amp; Duplicate</th>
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
                        <Badge variant="neutral">{app.source_code}</Badge>
                      </td>
                      <td className="space-y-1 py-3 pr-3">
                        <Badge variant="primary">{app.status}</Badge>
                        {typeof app.screening_score === "number" && (
                          <div>
                            <Badge variant={app.screening_score >= 60 ? "success" : "warning"}>
                              AI {app.screening_score}%
                            </Badge>
                          </div>
                        )}
                      </td>
                      <td className="space-y-1.5 py-3 pr-3">
                        {app.fake_cv_flagged && <Badge variant="danger">Flagged CV</Badge>}
                        {app.duplicate_detected ? (
                          <div>
                            <Badge variant="warning">Duplicate Linked</Badge>
                            <p className="mt-1 text-[11px] text-amber-800">
                              {app.duplicate_match_reason}
                            </p>
                          </div>
                        ) : (
                          <span className="text-ink-muted">Unique profile</span>
                        )}
                        {app.has_cv && (
                          <div>
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => void handleCvDownload(app)}
                            >
                              <i className="bi bi-file-earmark-arrow-down" aria-hidden="true" />
                              Download CV
                            </Button>
                          </div>
                        )}
                      </td>
                      <td className="py-3">
                        {canUpdateCandidate && (
                          <div className="flex flex-wrap gap-1.5">
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => void handleScreenApplication(app.id)}
                            >
                              Screen CV
                            </Button>
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => void handleApplicationStatus(app.id, "profile_complete")}
                            >
                              Mark Profile Complete
                            </Button>
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => void handleApplicationStatus(app.id, "on_hold")}
                            >
                              Hold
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
    </div>
  );
}
