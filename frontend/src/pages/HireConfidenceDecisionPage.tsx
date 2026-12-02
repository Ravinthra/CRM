import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { BlurFade } from "@/components/magicui/blur-fade";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  fetchApplicationFullHistoryApi,
  generateHireConfidenceReportApi,
  submitHrFinalDecisionApi,
  type ApplicationFullHistoryResponse,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatInrCtc } from "@/lib/utils";

export function HireConfidenceDecisionPage() {
  const { applicationId } = useParams();
  const { hasPermission } = useAuth();
  const canGenerateReport = hasPermission("interviews.create");
  const canApproveDecision = hasPermission("interviews.approve");

  const [history, setHistory] = useState<ApplicationFullHistoryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [savingDecision, setSavingDecision] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [decision, setDecision] = useState<"selected" | "rejected" | "on_hold">("selected");
  const [commRating, setCommRating] = useState("4");
  const [cultureRating, setCultureRating] = useState("4");
  const [compAlignment, setCompAlignment] = useState("Aligned within annual INR CTC range");
  const [feedbackNotes, setFeedbackNotes] = useState("");
  const [decisionReason, setDecisionReason] = useState("");

  const loadEpochRef = useRef(0);
  const formDirtyRef = useRef(false);

  const loadHistory = useCallback(async () => {
    if (!applicationId) return;
    const epoch = ++loadEpochRef.current;
    setLoading(true);
    setError(null);
    try {
      const data = await fetchApplicationFullHistoryApi(applicationId);
      if (epoch !== loadEpochRef.current) return;
      setHistory(data);
      if (!formDirtyRef.current && data.hr_feedback.length > 0) {
        const latest = data.hr_feedback[0];
        if (
          latest.decision === "selected" ||
          latest.decision === "rejected" ||
          latest.decision === "on_hold"
        ) {
          setDecision(latest.decision);
        }
        setFeedbackNotes(latest.feedback_notes);
        setDecisionReason(latest.decision_reason);
        setCompAlignment(latest.compensation_alignment || "");
      }
    } catch {
      if (epoch !== loadEpochRef.current) return;
      setError("Application HR dossier not found or outside your assigned scope.");
    } finally {
      if (epoch === loadEpochRef.current) setLoading(false);
    }
  }, [applicationId]);

  useEffect(() => {
    void loadHistory();
  }, [loadHistory]);

  const handleGenerateConfidence = async () => {
    if (!applicationId) return;
    setGenerating(true);
    setError(null);
    setNotice(null);
    try {
      const report = await generateHireConfidenceReportApi(applicationId);
      setNotice(
        `AI Hire Confidence report generated: ${report.confidence_score}% — ${report.recommendation}.`
      );
      await loadHistory();
    } catch {
      setError("Unable to generate Hire Confidence report.");
    } finally {
      setGenerating(false);
    }
  };

  const handleSaveDecision = async (e: FormEvent) => {
    e.preventDefault();
    if (!applicationId) return;
    if (!feedbackNotes.trim()) {
      setError("HR interview feedback notes are mandatory before saving any final decision.");
      return;
    }
    if (!decisionReason.trim()) {
      setError("Written decision reason is mandatory before saving Selected / Rejected / On hold.");
      return;
    }
    setSavingDecision(true);
    setError(null);
    setNotice(null);
    try {
      const res = await submitHrFinalDecisionApi(applicationId, {
        decision,
        feedback_notes: feedbackNotes.trim(),
        decision_reason: decisionReason.trim(),
        communication_rating: Number(commRating) || 4,
        culture_fit_rating: Number(cultureRating) || 4,
        compensation_alignment: compAlignment.trim(),
        hr_interview_id: history?.hr_interviews[0]?.id || null,
      });
      formDirtyRef.current = false;
      setNotice(
        `Saved final HR decision (${res.feedback.decision}). Application status updated to ${res.application_status}.`
      );
      await loadHistory();
    } catch {
      setError(
        "Unable to save HR decision. Ensure your role holds HR Manager approval permission (interviews.approve)."
      );
    } finally {
      setSavingDecision(false);
    }
  };

  if (loading) {
    return (
      <Card>
        <CardContent className="p-6 text-sm text-ink-secondary">
          Loading multi-round candidate dossier &amp; Hire Confidence report...
        </CardContent>
      </Card>
    );
  }

  if (!history) {
    return (
      <Card>
        <CardContent className="space-y-3 p-6 text-sm">
          <p className="text-danger">{error || "Dossier unavailable."}</p>
          <Button variant="outline" size="sm" asChild>
            <Link to="/app/hr-interviews">Back to HR &amp; Client Decisions</Link>
          </Button>
        </CardContent>
      </Card>
    );
  }

  const latestReport = history.latest_hire_confidence_report;
  const chartData = [
    { stage: "Screening", score: history.screening?.match_score ?? 0 },
    { stage: "Aptitude", score: history.aptitude?.score_percentage ?? 0 },
    { stage: "Integrity", score: history.aptitude?.integrity_score ?? 0 },
    { stage: "Round 1", score: history.round1?.scorecard?.weighted_total_score ?? 0 },
    { stage: "Round 2", score: history.round2?.total_score ?? 0 },
    { stage: "Confidence", score: latestReport?.confidence_score ?? 0 },
  ];

  return (
    <div className="space-y-6">
      <BlurFade delay={0.04}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <Link to="/app/hr-interviews" className="text-xs font-medium text-primary hover:underline">
              &larr; Back to HR &amp; Client Decisions
            </Link>
            <h1 className="mt-1 text-2xl font-bold tracking-tight text-ink">
              {history.candidate.full_name} — HR Dossier
            </h1>
            <p className="text-sm text-ink-secondary">
              {history.application.job_title} · {history.candidate.total_experience_years} yrs exp ·
              Expected CTC{" "}
              {history.candidate.expected_salary_inr
                ? formatInrCtc(
                    history.candidate.expected_salary_inr,
                    history.candidate.expected_salary_inr
                  )
                : "Not specified"}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge
              variant={
                history.application.status === "selected"
                  ? "success"
                  : history.application.status === "rejected"
                    ? "danger"
                    : "primary"
              }
            >
              Status: {history.application.status}
            </Badge>
            {canGenerateReport && (
              <Button size="sm" disabled={generating} onClick={() => void handleGenerateConfidence()}>
                {generating ? "Synthesizing..." : "Generate AI Hire Confidence"}
              </Button>
            )}
          </div>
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

      {/* One-Page AI Hire Confidence Synthesis */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <Card className="min-w-0 lg:col-span-6">
          <CardHeader>
            <CardTitle>AI Hire Confidence Report (One-Page Summary)</CardTitle>
            <CardDescription>
              Weighted synthesis from Shared AI Gateway — advisory only; HR makes final selection.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {!latestReport ? (
              <div className="rounded-lg border border-dashed border-border p-5 text-xs text-ink-muted">
                No Hire Confidence report generated yet. Click &quot;Generate AI Hire Confidence&quot;
                to aggregate Screening, Aptitude, Round 1, Round 2, and Client feedback.
              </div>
            ) : (
              <>
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-primary-border bg-primary-pale/50 p-4">
                  <div>
                    <p className="text-xs font-medium text-primary-deep">Overall Confidence</p>
                    <p className="text-3xl font-bold text-primary">
                      {latestReport.confidence_score}%
                    </p>
                  </div>
                  <div className="min-w-0 sm:text-right">
                    <Badge variant="primary" className="whitespace-normal text-left">
                      {latestReport.recommendation}
                    </Badge>
                    <p className="mt-1 text-[11px] text-ink-muted">
                      Model: {latestReport.model_version}
                    </p>
                  </div>
                </div>
                <p className="text-xs text-ink-secondary">{latestReport.summary}</p>
                <div className="grid gap-3 sm:grid-cols-2 text-xs">
                  <div className="rounded-lg border border-border bg-canvas p-3">
                    <p className="font-semibold text-ink">Verified Strengths</p>
                    <ul className="mt-1.5 list-disc space-y-1 pl-4 text-ink-secondary">
                      {(latestReport.evidence.strengths || []).map((s, i) => (
                        <li key={i}>{s}</li>
                      ))}
                    </ul>
                  </div>
                  <div className="rounded-lg border border-border bg-canvas p-3">
                    <p className="font-semibold text-ink">Risks &amp; Gaps to Probe</p>
                    <ul className="mt-1.5 list-disc space-y-1 pl-4 text-ink-secondary">
                      {(latestReport.evidence.risks_and_gaps || ["No critical flags detected"]).map(
                        (g, i) => (
                          <li key={i}>{g}</li>
                        )
                      )}
                    </ul>
                  </div>
                </div>
              </>
            )}
          </CardContent>
        </Card>

        <Card className="min-w-0 lg:col-span-6">
          <CardHeader>
            <CardTitle>Cross-Round Score Comparison</CardTitle>
            <CardDescription>
              Uniform 0–100 scale across AI Screening, Aptitude Integrity, Round 1, and Round 2.
            </CardDescription>
          </CardHeader>
          <CardContent className="h-72 min-w-0 overflow-hidden">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData} margin={{ top: 10, right: 16, left: -12, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="stage" tick={{ fontSize: 11, fill: "#475569" }} />
                <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: "#475569" }} />
                <Tooltip />
                <Bar dataKey="score" fill="#2563EB" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
      </div>

      {/* Stage Evidence & Client Feedback */}
      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4 text-xs">
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">Resume Screening</CardTitle>
          </CardHeader>
          <CardContent className="space-y-1.5 text-ink-secondary">
            <p className="text-lg font-bold text-ink">
              {history.screening ? `${history.screening.match_score}%` : "Not Run"}
            </p>
            <p>{history.screening?.reason_summary || "No screening data yet."}</p>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">Aptitude &amp; Proctoring</CardTitle>
          </CardHeader>
          <CardContent className="space-y-1.5 text-ink-secondary">
            <p className="text-lg font-bold text-ink">
              {history.aptitude ? `${history.aptitude.score_percentage}%` : "Not Run"}
            </p>
            {history.aptitude && (
              <p>
                Integrity: {history.aptitude.integrity_score}/100 (
                {history.aptitude.integrity_review_status})
              </p>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">AI Round 1 Interview</CardTitle>
          </CardHeader>
          <CardContent className="space-y-1.5 text-ink-secondary">
            <p className="text-lg font-bold text-ink">
              {history.round1?.scorecard
                ? `${history.round1.scorecard.weighted_total_score}%`
                : "Not Completed"}
            </p>
            <p>{history.round1?.scorecard?.summary_reason || "No Round 1 scorecard yet."}</p>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">Round 2 Coding / Practical</CardTitle>
          </CardHeader>
          <CardContent className="space-y-1.5 text-ink-secondary">
            <p className="text-lg font-bold text-ink">
              {history.round2 ? `${history.round2.total_score}%` : "Not Completed"}
            </p>
            <p>
              {history.round2
                ? history.round2.plagiarism_flagged
                  ? `Plagiarism Alert (${history.round2.max_plagiarism_percent}%)`
                  : history.round2.ai_evaluation_summary
                : "No Round 2 submission yet."}
            </p>
          </CardContent>
        </Card>
      </div>

      {/* HR Decision & Feedback Form */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <Card className="min-w-0 lg:col-span-7">
          <CardHeader>
            <CardTitle>HR Manager Selection Decision</CardTitle>
            <CardDescription>
              Final human authority — requires BOTH interview feedback notes AND a written decision
              reason (interviews.approve permission required).
            </CardDescription>
          </CardHeader>
          <CardContent>
            {!canApproveDecision ? (
              <div className="rounded-lg border border-amber-200 bg-amber-50 p-4 text-xs text-amber-800">
                Read-only for your current role: saving Selected / Rejected / On hold requires the{" "}
                <strong>HR Manager</strong> approval permission (<code>interviews.approve</code>).
              </div>
            ) : (
              <form className="space-y-4" onSubmit={handleSaveDecision}>
                <div className="grid gap-3 sm:grid-cols-3">
                  <div>
                    <Label htmlFor="hr-decision-select">Final Decision</Label>
                    <select
                      id="hr-decision-select"
                      value={decision}
                      onChange={(e) => {
                        formDirtyRef.current = true;
                        setDecision(e.target.value as "selected" | "rejected" | "on_hold");
                      }}
                      className="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 text-sm text-ink"
                    >
                      <option value="selected">Selected</option>
                      <option value="on_hold">On hold</option>
                      <option value="rejected">Rejected</option>
                    </select>
                  </div>
                  <div>
                    <Label htmlFor="hr-comm-rating">Communication (1–5)</Label>
                    <Input
                      id="hr-comm-rating"
                      type="number"
                      min={1}
                      max={5}
                      value={commRating}
                      onChange={(e) => {
                        formDirtyRef.current = true;
                        setCommRating(e.target.value);
                      }}
                    />
                  </div>
                  <div>
                    <Label htmlFor="hr-culture-rating">Culture Fit (1–5)</Label>
                    <Input
                      id="hr-culture-rating"
                      type="number"
                      min={1}
                      max={5}
                      value={cultureRating}
                      onChange={(e) => {
                        formDirtyRef.current = true;
                        setCultureRating(e.target.value);
                      }}
                    />
                  </div>
                </div>
                <div>
                  <Label htmlFor="hr-comp-align">Compensation &amp; Notice Period Alignment</Label>
                  <Input
                    id="hr-comp-align"
                    value={compAlignment}
                    onChange={(e) => {
                      formDirtyRef.current = true;
                      setCompAlignment(e.target.value);
                    }}
                  />
                </div>
                <div>
                  <Label htmlFor="hr-feedback-notes">HR Interview Feedback Notes (Mandatory)</Label>
                  <Textarea
                    id="hr-feedback-notes"
                    rows={3}
                    value={feedbackNotes}
                    onChange={(e) => {
                      formDirtyRef.current = true;
                      setFeedbackNotes(e.target.value);
                    }}
                    placeholder="Structured HR interview observations, motivation, compensation fit, and notice timeline..."
                  />
                </div>
                <div>
                  <Label htmlFor="hr-decision-reason">Written Decision Reason (Mandatory)</Label>
                  <Textarea
                    id="hr-decision-reason"
                    rows={2}
                    value={decisionReason}
                    onChange={(e) => {
                      formDirtyRef.current = true;
                      setDecisionReason(e.target.value);
                    }}
                    placeholder="Clear justification for Selected / Rejected / On hold recorded in audit trail..."
                  />
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button type="submit" disabled={savingDecision}>
                    {savingDecision ? "Saving HR Decision..." : "Save HR Decision"}
                  </Button>
                  {history.application.status === "selected" && (
                    <Button size="sm" variant="outline" asChild>
                      <Link to={`/app/offers?application_id=${applicationId}`}>
                        Draft Offer Letter
                      </Link>
                    </Button>
                  )}
                </div>
              </form>
            )}
          </CardContent>
        </Card>

        <Card className="min-w-0 lg:col-span-5">
          <CardHeader>
            <CardTitle>Client Review &amp; HR History</CardTitle>
            <CardDescription>Audit-backed review log across client and HR stages.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            {history.hr_interviews.map((iv) => (
              <div key={iv.id} className="rounded-lg border border-border bg-canvas p-3 space-y-1">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-ink">
                    {iv.meeting_provider === "google_meet" ? "Google Meet" : "Microsoft Teams"} HR Slot
                  </span>
                  <Badge variant="primary">{iv.final_decision}</Badge>
                </div>
                <p className="text-ink-secondary">
                  {new Date(iv.scheduled_start_at).toLocaleString()} · {iv.calendar_sync_mode}
                </p>
                <p className="break-all text-primary">{iv.meeting_link}</p>
              </div>
            ))}
            {history.client_reviews.map((cr) => (
              <div
                key={cr.share_id}
                className="rounded-lg border border-border bg-canvas p-3 space-y-1"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-ink">Client: {cr.client_name}</span>
                  <Badge variant={cr.status === "approved" ? "success" : "neutral"}>
                    {cr.status}
                  </Badge>
                </div>
                {cr.decision_comment && (
                  <p className="text-ink-secondary">{cr.decision_comment}</p>
                )}
              </div>
            ))}
            {history.hr_feedback.map((hf) => (
              <div key={hf.id} className="rounded-lg border border-primary-border bg-primary-pale/40 p-3 space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-primary-deep">
                    HR Feedback ({hf.author_name})
                  </span>
                  <Badge variant={hf.decision === "selected" ? "success" : "warning"}>
                    {hf.decision}
                  </Badge>
                </div>
                <p className="text-ink">{hf.feedback_notes}</p>
                <p className="text-ink-secondary">
                  <strong>Reason:</strong> {hf.decision_reason}
                </p>
              </div>
            ))}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
