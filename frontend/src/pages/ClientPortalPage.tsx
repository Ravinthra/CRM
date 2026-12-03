import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";

import { BlurFade } from "@/components/magicui/blur-fade";
import { SecurityEnrollmentCard } from "@/components/SecurityEnrollmentCard";
import { SupersetEmbedCard } from "@/components/SupersetEmbedCard";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  approveClientPortalJobApi,
  createClientPortalJobRequestApi,
  fetchClientAnalyticsApi,
  fetchClientPortalJobRequestsApi,
  fetchClientPortalJobsApi,
  fetchClientOffersApi,
  fetchClientPortalSummaryApi,
  fetchClientSharedCandidateDetailApi,
  fetchClientSharedCandidatesApi,
  fetchClientSharedRecordingApi,
  fetchClientSupersetEmbedApi,
  submitClientSharedCandidateDecisionApi,
  type AnalyticsDashboardResponse,
  type ApplicationFullHistoryResponse,
  type ClientJobRequestRecord,
  type JobRecord,
  type OfferClientSummaryRecord,
  type PortalSummaryResponse,
  type SharedCandidateRecordItem,
  type SupersetEmbedResponse,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatInrCtc } from "@/lib/utils";

export function ClientPortalPage() {
  const { logout } = useAuth();
  const navigate = useNavigate();

  const [summary, setSummary] = useState<PortalSummaryResponse | null>(null);
  const [agencyJobs, setAgencyJobs] = useState<JobRecord[]>([]);
  const [jobRequests, setJobRequests] = useState<ClientJobRequestRecord[]>([]);
  const [sharedCandidates, setSharedCandidates] = useState<SharedCandidateRecordItem[]>([]);
  const [clientOffers, setClientOffers] = useState<OfferClientSummaryRecord[]>([]);
  const [clientAnalytics, setClientAnalytics] = useState<AnalyticsDashboardResponse | null>(null);
  const [clientSuperset, setClientSuperset] = useState<SupersetEmbedResponse | null>(null);
  const [selectedShareId, setSelectedShareId] = useState<string>("");
  const [selectedDetail, setSelectedDetail] = useState<{
    share: SharedCandidateRecordItem;
    history: ApplicationFullHistoryResponse;
  } | null>(null);
  const [recordingResult, setRecordingResult] = useState<string | null>(null);

  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Client Job Request form
  const [reqTitle, setReqTitle] = useState("");
  const [reqDepartment, setReqDepartment] = useState("Engineering");
  const [reqLocation, setReqLocation] = useState("Bengaluru / Hybrid");
  const [reqSkills, setReqSkills] = useState("Python, Django, PostgreSQL");
  const [reqMinSalary, setReqMinSalary] = useState("1500000");
  const [reqMaxSalary, setReqMaxSalary] = useState("2600000");
  const [reqOpenings, setReqOpenings] = useState("2");
  const [reqDescription, setReqDescription] = useState("");
  const [submittingRequest, setSubmittingRequest] = useState(false);

  // Client Candidate Feedback / Decision form
  const [clientComment, setClientComment] = useState("");
  const [savingDecision, setSavingDecision] = useState(false);

  const epochRef = useRef(0);

  const loadData = useCallback(async () => {
    const epoch = ++epochRef.current;
    try {
      const [sumData, jobsData, reqData, sharesData, offersData] = await Promise.all([
        fetchClientPortalSummaryApi(),
        fetchClientPortalJobsApi(),
        fetchClientPortalJobRequestsApi(),
        fetchClientSharedCandidatesApi(),
        fetchClientOffersApi().catch(() => [] as OfferClientSummaryRecord[]),
      ]);
      if (epoch !== epochRef.current) return;
      setSummary(sumData);
      setAgencyJobs(jobsData);
      setJobRequests(reqData);
      setSharedCandidates(sharesData);
      setClientOffers(offersData);
      if (sharesData.length > 0) {
        setSelectedShareId((prev) => prev || sharesData[0].id);
      }
      void fetchClientAnalyticsApi()
        .then((analyticsData) => {
          if (epoch === epochRef.current) {
            setClientAnalytics(analyticsData);
          }
        })
        .catch(() => {});
      void fetchClientSupersetEmbedApi()
        .then((embedData) => {
          if (epoch === epochRef.current) {
            setClientSuperset(embedData);
          }
        })
        .catch(() => {});
    } catch {
      if (epoch !== epochRef.current) return;
      setError("Unable to load Client Portal workspace.");
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const loadShareDetail = useCallback(async (shareId: string) => {
    if (!shareId) {
      setSelectedDetail(null);
      return;
    }
    setRecordingResult(null);
    try {
      const data = await fetchClientSharedCandidateDetailApi(shareId);
      setSelectedDetail(data);
    } catch {
      setError("Unable to load shared candidate dossier.");
    }
  }, []);

  useEffect(() => {
    if (selectedShareId) {
      void loadShareDetail(selectedShareId);
    }
  }, [selectedShareId, loadShareDetail]);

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

  const handleSubmitJobRequest = async (e: FormEvent) => {
    e.preventDefault();
    if (!reqTitle.trim() || !reqDescription.trim()) {
      setError("Please enter a job title and role description for your requisition request.");
      return;
    }
    setSubmittingRequest(true);
    setError(null);
    setNotice(null);
    try {
      const created = await createClientPortalJobRequestApi({
        title: reqTitle.trim(),
        department: reqDepartment.trim() || "Engineering",
        location: reqLocation.trim() || "Bengaluru, India",
        description: reqDescription.trim(),
        skills_json: reqSkills
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        salary_min_inr: Number(reqMinSalary) || 600000,
        salary_max_inr: Number(reqMaxSalary) || 1800000,
        openings_count: Number(reqOpenings) || 1,
      });
      setJobRequests((prev) => [created, ...prev]);
      setReqTitle("");
      setReqDescription("");
      setNotice(`Job requisition request "${created.title}" submitted to the agency team.`);
    } catch {
      setError("Unable to submit client job request. Verify salary & experience ranges.");
    } finally {
      setSubmittingRequest(false);
    }
  };

  const handleCandidateDecision = async (
    action: "comment" | "shortlisted" | "approved" | "rejected"
  ) => {
    if (!selectedShareId) return;
    if ((action === "comment" || action === "rejected") && !clientComment.trim()) {
      setError(
        action === "rejected"
          ? "A written comment/reason is mandatory when rejecting a shared candidate."
          : "Please enter a comment before saving feedback."
      );
      return;
    }
    setSavingDecision(true);
    setError(null);
    setNotice(null);
    try {
      const res = await submitClientSharedCandidateDecisionApi(selectedShareId, {
        action,
        comment: clientComment.trim(),
      });
      setSharedCandidates((prev) =>
        prev.map((item) => (item.id === selectedShareId ? res.share : item))
      );
      setClientComment("");
      setNotice(`Saved client decision: ${res.share.status} (${res.share.candidate_name}).`);
      await loadShareDetail(selectedShareId);
    } catch {
      setError("Unable to submit client review decision.");
    } finally {
      setSavingDecision(false);
    }
  };

  const handleCheckRecordingAccess = async () => {
    if (!selectedShareId) return;
    setError(null);
    try {
      const payload = await fetchClientSharedRecordingApi(selectedShareId);
      setRecordingResult(
        payload.recordings.length > 0
          ? `Permitted (${payload.recordings.length} recording): ${payload.recordings[0].transcript_excerpt || "Audio stream verified"}`
          : "Permitted, no Round 1 recording uploaded yet."
      );
    } catch {
      setRecordingResult(
        "Restricted (403): Interview recording & transcript access has not been permitted by the agency recruiter."
      );
    }
  };

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="border-b border-border bg-surface">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3 sm:px-6">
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

      <main className="mx-auto max-w-6xl space-y-6 px-4 py-6 sm:px-6">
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
          <BlurFade delay={0.04}>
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
              <CardContent className="space-y-2 text-sm text-ink-secondary">
                <p>{summary.phase_note}</p>
                <div className="rounded-lg border border-primary-border bg-primary-pale/50 p-3 text-xs text-primary-deep">
                  Tenant &amp; portal isolation active: only explicitly shared candidates and your
                  organization&apos;s agency jobs are visible here.
                </div>
              </CardContent>
            </Card>
          </BlurFade>
        )}

        <SecurityEnrollmentCard
          title="Client Passkey &amp; Authenticator Security"
          description="Add a passkey or Authenticator App (pyotp) after initial setup-code onboarding."
        />

        {/* Section 1: Client Job Requisition Requests */}
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle>Raise Job Requisition Request</CardTitle>
              <CardDescription>
                Request a new hiring mandate for agency recruiters to convert and publish.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form className="space-y-3" onSubmit={handleSubmitJobRequest}>
                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <Label htmlFor="client-req-title">Job Title</Label>
                    <Input
                      id="client-req-title"
                      value={reqTitle}
                      onChange={(e) => setReqTitle(e.target.value)}
                      placeholder="e.g., Principal Backend Engineer"
                      required
                    />
                  </div>
                  <div>
                    <Label htmlFor="client-req-dept">Department</Label>
                    <Input
                      id="client-req-dept"
                      value={reqDepartment}
                      onChange={(e) => setReqDepartment(e.target.value)}
                    />
                  </div>
                </div>
                <div className="grid gap-3 sm:grid-cols-3">
                  <div>
                    <Label htmlFor="client-req-loc">Location</Label>
                    <Input
                      id="client-req-loc"
                      value={reqLocation}
                      onChange={(e) => setReqLocation(e.target.value)}
                    />
                  </div>
                  <div>
                    <Label htmlFor="client-req-min-ctc">Min CTC (INR)</Label>
                    <Input
                      id="client-req-min-ctc"
                      type="number"
                      value={reqMinSalary}
                      onChange={(e) => setReqMinSalary(e.target.value)}
                    />
                  </div>
                  <div>
                    <Label htmlFor="client-req-max-ctc">Max CTC (INR)</Label>
                    <Input
                      id="client-req-max-ctc"
                      type="number"
                      value={reqMaxSalary}
                      onChange={(e) => setReqMaxSalary(e.target.value)}
                    />
                  </div>
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <Label htmlFor="client-req-skills">Key Skills (comma separated)</Label>
                    <Input
                      id="client-req-skills"
                      value={reqSkills}
                      onChange={(e) => setReqSkills(e.target.value)}
                    />
                  </div>
                  <div>
                    <Label htmlFor="client-req-openings">Openings</Label>
                    <Input
                      id="client-req-openings"
                      type="number"
                      min={1}
                      value={reqOpenings}
                      onChange={(e) => setReqOpenings(e.target.value)}
                    />
                  </div>
                </div>
                <div>
                  <Label htmlFor="client-req-desc">Role Description &amp; Requirements</Label>
                  <Textarea
                    id="client-req-desc"
                    rows={3}
                    value={reqDescription}
                    onChange={(e) => setReqDescription(e.target.value)}
                    placeholder="Core responsibilities, team context, and must-have engineering competencies..."
                    required
                  />
                </div>
                <Button type="submit" disabled={submittingRequest}>
                  {submittingRequest ? "Submitting..." : "Submit Job Request"}
                </Button>
              </form>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Submitted Job Requests ({jobRequests.length})</CardTitle>
              <CardDescription>
                Track recruiter conversion into approved agency jobs.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              {jobRequests.length === 0 ? (
                <p className="text-xs text-ink-muted">No job requests raised yet.</p>
              ) : (
                jobRequests.map((req) => (
                  <div
                    key={req.id}
                    className="rounded-lg border border-border bg-canvas p-3 text-xs space-y-1.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-sm font-semibold text-ink">{req.title}</span>
                      <Badge
                        variant={req.status === "converted" ? "success" : "primary"}
                      >
                        {req.status}
                      </Badge>
                    </div>
                    <p className="text-ink-secondary">
                      {req.location} · {formatInrCtc(req.salary_min_inr, req.salary_max_inr)} ·{" "}
                      {req.openings_count} opening(s)
                    </p>
                    {req.converted_job_title && (
                      <p className="text-primary-deep font-medium">
                        Linked Job: {req.converted_job_title} ({req.converted_job_status})
                      </p>
                    )}
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </div>

        {/* Section 2: Agency Job Requisitions Approval */}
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

        {/* Section 3: Shared Candidates Review & Shortlisting */}
        <Card>
          <CardHeader>
            <CardTitle>Shared Candidates for Client Review ({sharedCandidates.length})</CardTitle>
            <CardDescription>
              Inspect multi-round evaluation reports for candidates explicitly shared by your recruiter.
            </CardDescription>
          </CardHeader>
          <CardContent className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <div className="min-w-0 space-y-2.5 lg:col-span-5">
              {sharedCandidates.length === 0 ? (
                <div className="rounded-lg border border-dashed border-border p-4 text-xs text-ink-muted">
                  No candidates have been shared with your Client account yet.
                </div>
              ) : (
                sharedCandidates.map((sh) => {
                  const isActive = sh.id === selectedShareId;
                  return (
                    <button
                      type="button"
                      key={sh.id}
                      onClick={() => setSelectedShareId(sh.id)}
                      className={`w-full rounded-lg border p-3.5 text-left transition-colors ${
                        isActive
                          ? "border-primary bg-primary-pale/70"
                          : "border-border bg-canvas hover:bg-primary-pale/30"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <p className="text-sm font-bold text-ink">{sh.candidate_name}</p>
                          <p className="text-xs text-ink-secondary">
                            {sh.job_title}
                          </p>
                        </div>
                        <Badge
                          variant={
                            sh.status === "approved"
                              ? "success"
                              : sh.status === "rejected"
                                ? "danger"
                                : "primary"
                          }
                        >
                          {sh.status}
                        </Badge>
                      </div>
                      <div className="mt-2 flex flex-wrap gap-2 text-[11px] text-ink-muted">
                        <span>Screening: {sh.stage_summary.screening_score ?? "—"}%</span>
                        <span>R1: {sh.stage_summary.round1_score ?? "—"}%</span>
                        <span>R2: {sh.stage_summary.round2_score ?? "—"}%</span>
                      </div>
                    </button>
                  );
                })
              )}
            </div>

            <div className="min-w-0 lg:col-span-7">
              {!selectedDetail ? (
                <div className="rounded-lg border border-border bg-canvas p-6 text-center text-xs text-ink-muted">
                  Select a shared candidate from the list to inspect full round scores and submit feedback.
                </div>
              ) : (
                <div className="space-y-4 rounded-xl border border-border bg-canvas p-4">
                  <div className="flex flex-wrap items-start justify-between gap-2 border-b border-border pb-3">
                    <div>
                      <h3 className="text-base font-bold text-ink">
                        {selectedDetail.history.candidate.full_name}
                      </h3>
                      <p className="text-xs text-ink-secondary">
                        {selectedDetail.history.application.job_title} ·{" "}
                        {selectedDetail.history.candidate.total_experience_years} yrs exp ·{" "}
                        {selectedDetail.history.candidate.current_location || "Location on file"}
                      </p>
                    </div>
                    <Badge variant="primary">
                      App Status: {selectedDetail.history.application.status}
                    </Badge>
                  </div>

                  {/* Multi-round scorecards */}
                  <div className="grid gap-2.5 sm:grid-cols-4">
                    <div className="rounded-lg border border-border bg-surface p-2.5">
                      <p className="text-[11px] text-ink-muted">AI Screening</p>
                      <p className="text-base font-bold text-primary">
                        {selectedDetail.history.screening
                          ? `${selectedDetail.history.screening.match_score}%`
                          : "—"}
                      </p>
                    </div>
                    <div className="rounded-lg border border-border bg-surface p-2.5">
                      <p className="text-[11px] text-ink-muted">Aptitude</p>
                      <p className="text-base font-bold text-ink">
                        {selectedDetail.history.aptitude
                          ? `${selectedDetail.history.aptitude.score_percentage}%`
                          : "—"}
                      </p>
                    </div>
                    <div className="rounded-lg border border-border bg-surface p-2.5">
                      <p className="text-[11px] text-ink-muted">AI Round 1</p>
                      <p className="text-base font-bold text-ink">
                        {selectedDetail.history.round1?.scorecard
                          ? `${selectedDetail.history.round1.scorecard.weighted_total_score}%`
                          : "—"}
                      </p>
                    </div>
                    <div className="rounded-lg border border-border bg-surface p-2.5">
                      <p className="text-[11px] text-ink-muted">Round 2 Practical</p>
                      <p className="text-base font-bold text-ink">
                        {selectedDetail.history.round2
                          ? `${selectedDetail.history.round2.total_score}%`
                          : "—"}
                      </p>
                    </div>
                  </div>

                  {/* Skills & Recruiter Note */}
                  {selectedDetail.share.share_note && (
                    <div className="rounded-lg border border-primary-border bg-primary-pale/50 p-3 text-xs text-primary-deep">
                      <strong>Recruiter Shortlist Note:</strong> {selectedDetail.share.share_note}
                    </div>
                  )}

                  {/* Recording Access Gate */}
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-surface p-3 text-xs">
                    <div>
                      <p className="font-semibold text-ink">
                        Interview Recording &amp; Transcript Access
                      </p>
                      <p className="text-ink-muted">
                        {selectedDetail.share.allow_recording_access
                          ? "Permitted by agency recruiter (audit logged per view)."
                          : "Restricted by default — scores and summaries remain visible."}
                      </p>
                    </div>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => void handleCheckRecordingAccess()}
                    >
                      Check Permitted Recording
                    </Button>
                  </div>
                  {recordingResult && (
                    <div className="rounded-lg border border-border bg-surface p-2.5 text-xs text-ink-secondary">
                      {recordingResult}
                    </div>
                  )}

                  {/* Client Review Actions */}
                  <div className="space-y-2 border-t border-border pt-3">
                    <Label htmlFor="client-candidate-comment">
                      Client Review Comment / Interview Decision Reason
                    </Label>
                    <Textarea
                      id="client-candidate-comment"
                      rows={3}
                      value={clientComment}
                      onChange={(e) => setClientComment(e.target.value)}
                      placeholder="Add technical/domain feedback, hiring manager observations, or reason for rejection..."
                    />
                    <div className="flex flex-wrap gap-2">
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={savingDecision}
                        onClick={() => void handleCandidateDecision("comment")}
                      >
                        Save Comment
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={savingDecision}
                        onClick={() => void handleCandidateDecision("shortlisted")}
                      >
                        Client Shortlist
                      </Button>
                      <Button
                        size="sm"
                        disabled={savingDecision}
                        onClick={() => void handleCandidateDecision("approved")}
                      >
                        Approve for HR Interview
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        className="border-red-300 text-danger hover:bg-red-50 hover:text-danger"
                        disabled={savingDecision}
                        onClick={() => void handleCandidateDecision("rejected")}
                      >
                        Reject Candidate
                      </Button>
                    </div>
                  </div>

                  {/* Client Feedback History */}
                  {selectedDetail.share.feedback_entries.length > 0 && (
                    <div className="space-y-1.5 border-t border-border pt-3">
                      <p className="text-xs font-semibold text-ink">Client Review Trail</p>
                      {selectedDetail.share.feedback_entries.map((entry) => (
                        <div
                          key={entry.id}
                          className="rounded border border-border bg-surface px-3 py-2 text-xs"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-medium text-ink">
                              {entry.author_name} · <Badge variant="neutral">{entry.action}</Badge>
                            </span>
                            <span className="text-[11px] text-ink-muted">
                              {new Date(entry.created_at).toLocaleString()}
                            </span>
                          </div>
                          <p className="mt-1 text-ink-secondary">{entry.comment}</p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          </CardContent>
        </Card>

        {/* Agency Hiring Analytics (Scoped to Agency Jobs Only) */}
        {clientAnalytics && (
          <Card className="border-primary-border">
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle>Agency Hiring Analytics</CardTitle>
                  <CardDescription>
                    Real-time hiring funnel and conversion metrics scoped strictly to your agency
                    jobs.
                  </CardDescription>
                </div>
                <Badge variant="primary">Agency Scope Only</Badge>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <div className="rounded-lg border border-border bg-primary-pale/30 p-3">
                  <p className="text-[11px] font-medium text-ink-secondary">Open Agency Jobs</p>
                  <p className="mt-1 text-xl font-bold text-primary">
                    {clientAnalytics.kpis.open_jobs}
                  </p>
                </div>
                <div className="rounded-lg border border-border bg-primary-pale/30 p-3">
                  <p className="text-[11px] font-medium text-ink-secondary">Shortlist Rate</p>
                  <p className="mt-1 text-xl font-bold text-primary">
                    {clientAnalytics.kpis.shortlist_rate_pct}%
                  </p>
                </div>
                <div className="rounded-lg border border-border bg-primary-pale/30 p-3">
                  <p className="text-[11px] font-medium text-ink-secondary">Offers Accepted</p>
                  <p className="mt-1 text-xl font-bold text-primary">
                    {clientAnalytics.offers.accepted} / {clientAnalytics.offers.sent_total}
                  </p>
                </div>
                <div className="rounded-lg border border-border bg-primary-pale/30 p-3">
                  <p className="text-[11px] font-medium text-ink-secondary">Joined Candidates</p>
                  <p className="mt-1 text-xl font-bold text-primary">
                    {clientAnalytics.joinings.joined}
                  </p>
                </div>
              </div>
              <div className="flex flex-wrap gap-2">
                {clientAnalytics.funnel.map((stage) => (
                  <Badge key={stage.stage} variant="neutral">
                    {stage.label}: {stage.count}
                  </Badge>
                ))}
              </div>
              {clientSuperset && (
                <SupersetEmbedCard
                  embed={clientSuperset}
                  title="Agency Superset BI View (Server-Locked to Client)"
                  subtitle="Read-only v_report_client_agency_summary & funnel metrics scoped strictly to your client organization."
                />
              )}
            </CardContent>
          </Card>
        )}

        {/* Section 3: Agency Offers & Joining Status (Read-Only) */}
        <Card>
          <CardHeader>
            <CardTitle>Agency Offers &amp; Joining Updates ({clientOffers.length})</CardTitle>
            <CardDescription>
              Read-only offer acceptance and joining progress for your agency job requisitions.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            {clientOffers.length === 0 ? (
              <p className="text-ink-muted">No agency offers released yet.</p>
            ) : (
              clientOffers.map((off) => (
                <div
                  key={off.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-canvas px-3 py-2"
                >
                  <div>
                    <p className="font-semibold text-ink">
                      {off.candidate_name} — {off.designation}
                    </p>
                    <p className="text-ink-secondary">
                      {off.job_title} · Expected Joining: {off.joining_date}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant={off.status === "accepted" ? "success" : "primary"}>
                      Offer: {off.status}
                    </Badge>
                    {off.joining_status && (
                      <Badge variant={off.joining_status === "joined" ? "success" : "neutral"}>
                        Joining: {off.joining_status}
                      </Badge>
                    )}
                  </div>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </main>
    </div>
  );
}
