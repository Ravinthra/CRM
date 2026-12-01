import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { BlurFade } from "@/components/magicui/blur-fade";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  fetchRound2AssignmentDetailApi,
  saveRound2ReviewerNotesApi,
  type AssessmentAttemptStaffRecord,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

export function Round2ReportPage() {
  const { attemptId } = useParams();
  const { hasPermission } = useAuth();
  const canReview = hasPermission("interviews.update");

  const [attempt, setAttempt] = useState<AssessmentAttemptStaffRecord | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [notes, setNotes] = useState("");
  const [clearFlag, setClearFlag] = useState(false);
  const [saving, setSaving] = useState(false);

  const loadEpochRef = useRef(0);
  const notesDirtyRef = useRef(false);

  const loadDetail = useCallback(async () => {
    if (!attemptId) return;
    const epoch = ++loadEpochRef.current;
    setLoading(true);
    setError(null);
    try {
      const data = await fetchRound2AssignmentDetailApi(attemptId);
      if (epoch !== loadEpochRef.current) return;
      setAttempt(data);
      if (!notesDirtyRef.current) {
        setNotes(data.reviewer_notes || "");
      }
    } catch {
      if (epoch !== loadEpochRef.current) return;
      setError("Round 2 assessment report not found or outside your assigned scope.");
    } finally {
      if (epoch === loadEpochRef.current) setLoading(false);
    }
  }, [attemptId]);

  useEffect(() => {
    void loadDetail();
  }, [loadDetail]);

  const handleSaveNotes = async (e: FormEvent) => {
    e.preventDefault();
    if (!attempt || !notes.trim()) {
      setError("Written reviewer feedback notes are mandatory.");
      return;
    }
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await saveRound2ReviewerNotesApi(attempt.id, {
        reviewer_notes: notes.trim(),
        clear_plagiarism_flag: clearFlag,
      });
      setAttempt(updated);
      notesDirtyRef.current = false;
      setNotice("Round 2 reviewer feedback saved and audit logged.");
    } catch {
      setError("Unable to save Round 2 reviewer notes.");
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <Card>
        <CardContent className="p-6 text-sm text-ink-secondary">
          Loading Round 2 assessment &amp; plagiarism report...
        </CardContent>
      </Card>
    );
  }

  if (!attempt) {
    return (
      <Card>
        <CardContent className="space-y-3 p-6">
          <p className="text-sm text-danger">{error || "Report unavailable."}</p>
          <Button variant="outline" size="sm" asChild>
            <Link to="/app/round2">Back to Round 2 Library</Link>
          </Button>
        </CardContent>
      </Card>
    );
  }

  const finalSubs = attempt.submissions.filter((s) => s.submission_type === "final_submit");
  const allFindings = finalSubs.flatMap((s) => s.plagiarism_findings || []);
  const chartData = (attempt.ai_evidence_json?.tasks || []).map((t, idx) => ({
    name: `${t.task_type.slice(0, 6).toUpperCase()} #${idx + 1}`,
    score: t.score_percent,
  }));

  return (
    <div className="space-y-6">
      <BlurFade delay={0.02}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <Button variant="outline" size="sm" asChild className="mb-2">
              <Link to="/app/round2">
                <i className="bi bi-arrow-left mr-1.5" aria-hidden="true" />
                Back to Round 2 Queue
              </Link>
            </Button>
            <h1 className="text-2xl font-bold text-ink">{attempt.assessment_title}</h1>
            <p className="text-sm text-ink-secondary">
              {attempt.candidate_name} ({attempt.candidate_email}) · {attempt.job_title} · Track:{" "}
              <strong>{attempt.role_track_label}</strong>
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant={attempt.passed ? "success" : "danger"}>
              {attempt.passed ? "PASSED Round 2" : attempt.status.toUpperCase()}
            </Badge>
            {attempt.plagiarism_flagged && (
              <Badge variant="danger">Plagiarism Flagged ({attempt.max_plagiarism_percent}%)</Badge>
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
        <div className="rounded-lg border border-primary-border bg-primary-pale p-3 text-xs text-primary-deep">
          {notice}
        </div>
      )}

      {attempt.plagiarism_flagged && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-xs text-danger">
          <p className="font-bold">
            High Code Similarity Alert ({attempt.max_plagiarism_percent}% match)
          </p>
          <p className="mt-1">
            Structural and token analysis matched another candidate&apos;s solution inside your
            organization. Review side-by-side submissions below before advancing.
          </p>
        </div>
      )}

      {/* Top Metrics */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-ink-muted">Weighted Total (Pass ≥ {attempt.pass_mark_percent}%)</p>
            <p className="mt-1 text-2xl font-bold text-primary">{attempt.total_score}%</p>
            <p className="mt-0.5 text-xs text-ink-secondary">
              {attempt.passed ? "Auto-advanced to Round 2 Passed" : "Below threshold or in progress"}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-ink-muted">Code Integrity Telemetry</p>
            <p className="mt-1 text-sm font-bold text-ink">
              Copy/Paste: {attempt.copy_paste_count} · Tab Switches: {attempt.tab_switch_count}
            </p>
            <p className="mt-0.5 text-xs text-ink-secondary">
              Logged events: {attempt.integrity_events_json.length}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-ink-muted">Plagiarism Peak Match</p>
            <p className="mt-1 text-2xl font-bold text-ink">{attempt.max_plagiarism_percent}%</p>
            <p className="mt-0.5 text-xs text-ink-secondary">
              Findings recorded: {allFindings.length}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-xs text-ink-muted">Sandbox Isolation</p>
            <p className="mt-1 text-sm font-bold text-ink">
              {(() => {
                const j0Mode =
                  finalSubs.find((s) => s.execution_mode !== "ai_rubric")?.execution_mode ||
                  finalSubs[0]?.execution_mode;
                return j0Mode ? `Judge0 (${j0Mode})` : "Judge0 Sandbox";
              })()}
            </p>
            <p className="mt-0.5 text-xs text-ink-secondary">
              Zero candidate code executed in Django/host
            </p>
          </CardContent>
        </Card>
      </div>

      {/* AI Evaluation & Chart */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">AI Round 2 Evaluation &amp; Task Breakdown</CardTitle>
          <CardDescription>
            {attempt.ai_evaluation_summary || "Pending submission."}
            {attempt.ai_model_version ? ` · Model: ${attempt.ai_model_version}` : ""}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-5">
          {chartData.length > 0 && (
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData} margin={{ top: 8, right: 12, left: 0, bottom: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="name" interval={0} tick={{ fontSize: 11, fill: "#475569" }} />
                  <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: "#475569" }} />
                  <Tooltip />
                  <Bar dataKey="score" fill="#2563EB" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}

          {allFindings.length > 0 && (
            <div className="space-y-2 rounded-lg border border-red-200 bg-red-50/70 p-4 text-xs">
              <h3 className="font-bold text-danger">Plagiarism Match Details</h3>
              {allFindings.map((f) => (
                <div key={f.id} className="rounded border border-red-200 bg-surface p-2.5">
                  <p className="font-semibold text-ink">
                    Matched with {f.matched_candidate_name} ({f.matched_candidate_email}) ·{" "}
                    <span className="text-danger">{f.similarity_percent}% similarity</span>
                  </p>
                  <p className="mt-0.5 text-ink-secondary">{f.summary}</p>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Per-Task Submissions & Execution Results */}
      <div className="space-y-4">
        <h2 className="text-base font-bold text-ink">Task Submissions &amp; Judge0 Test Cases</h2>
        {finalSubs.length === 0 ? (
          <Card>
            <CardContent className="p-4 text-xs text-ink-muted">
              Candidate has not submitted final Round 2 code yet.
            </CardContent>
          </Card>
        ) : (
          finalSubs.map((sub) => (
            <Card key={sub.id}>
              <CardHeader className="pb-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <CardTitle className="text-sm">{sub.problem_title}</CardTitle>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge variant="neutral">{sub.language.toUpperCase()}</Badge>
                    <Badge variant={Number(sub.score_percent) >= 60 ? "success" : "warning"}>
                      {sub.score_percent}% ({sub.passed_cases}/{sub.total_cases} cases)
                    </Badge>
                  </div>
                </div>
              </CardHeader>
              <CardContent className="min-w-0 space-y-3 text-xs">
                <pre className="max-h-56 max-w-full overflow-x-auto rounded-md border border-border bg-canvas p-3 font-mono text-[11px] text-ink">
                  {sub.source_code}
                </pre>
                {sub.project_summary && (
                  <div className="rounded-md border border-primary-border bg-primary-pale p-3 text-ink">
                    <strong>Project Notes:</strong> {sub.project_summary}
                  </div>
                )}
                {sub.execution_results.length > 0 && (
                  <div className="space-y-1.5">
                    {sub.execution_results.map((er) => (
                      <div
                        key={er.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded border border-border bg-surface px-3 py-2"
                      >
                        <div>
                          <span className="font-semibold text-ink">{er.case_label}</span>
                          {er.is_hidden && (
                            <span className="ml-1.5 text-[10px] font-semibold uppercase text-ink-muted">
                              (Hidden)
                            </span>
                          )}
                          {er.compile_output && (
                            <p className="text-[11px] text-danger">{er.compile_output}</p>
                          )}
                          {er.stderr && <p className="text-[11px] text-danger">{er.stderr}</p>}
                        </div>
                        <div className="flex items-center gap-2">
                          <span className="text-[11px] text-ink-muted">
                            {er.execution_time_ms}ms · {er.memory_kb}KB
                          </span>
                          <Badge variant={er.passed ? "success" : "danger"}>
                            {er.status_description}
                          </Badge>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          ))
        )}
      </div>

      {/* Mandatory Human Reviewer Feedback */}
      {canReview && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Reviewer Notes &amp; Integrity Sign-Off</CardTitle>
            <CardDescription>
              Saved with user identity and timestamp in audit logs.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form className="space-y-3" onSubmit={(e) => void handleSaveNotes(e)}>
              <Label htmlFor="r2-reviewer-notes">Reviewer Feedback Notes</Label>
              <Textarea
                id="r2-reviewer-notes"
                rows={3}
                value={notes}
                onChange={(e) => {
                  notesDirtyRef.current = true;
                  setNotes(e.target.value);
                }}
                placeholder="Document technical strengths, debugging quality, or plagiarism verification..."
              />
              {attempt.plagiarism_flagged && (
                <label className="flex items-center gap-2 text-xs text-ink-secondary">
                  <input
                    type="checkbox"
                    checked={clearFlag}
                    onChange={(e) => setClearFlag(e.target.checked)}
                    className="h-4 w-4 accent-primary"
                  />
                  <span>Clear plagiarism alert after manual code review (false positive)</span>
                </label>
              )}
              <Button size="sm" type="submit" disabled={saving}>
                {saving ? "Saving..." : "Save Reviewer Feedback"}
              </Button>
            </form>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
