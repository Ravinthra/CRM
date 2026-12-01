import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { CodeEditorPane } from "@/components/CodeEditorPane";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  fetchCandidateAssessmentDetailApi,
  recordCandidateIntegrityEventApi,
  runCandidateSampleTestsApi,
  startCandidateAssessmentApi,
  submitCandidateAssessmentApi,
  type AssessmentAttemptCandidateRecord,
  type CodeSubmissionRecord,
} from "@/lib/api";

export function CandidateAssessmentPage() {
  const { attemptId } = useParams();

  const [attempt, setAttempt] = useState<AssessmentAttemptCandidateRecord | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [rulesChecked, setRulesChecked] = useState(false);
  const [starting, setStarting] = useState(false);

  const [activeProbId, setActiveProbId] = useState<string>("");
  const [codeByProblem, setCodeByProblem] = useState<Record<string, string>>({});
  const [projectByProblem, setProjectByProblem] = useState<Record<string, string>>({});
  const [sampleRunByProblem, setSampleRunByProblem] = useState<Record<string, CodeSubmissionRecord>>({});
  const [runningSample, setRunningSample] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [remainingSeconds, setRemainingSeconds] = useState<number | null>(null);

  const loadEpochRef = useRef(0);

  const loadAttempt = useCallback(async () => {
    if (!attemptId) return;
    const epoch = ++loadEpochRef.current;
    setLoading(true);
    setError(null);
    try {
      const data = await fetchCandidateAssessmentDetailApi(attemptId);
      if (epoch !== loadEpochRef.current) return;
      setAttempt(data);
      setActiveProbId((prev) =>
        prev && data.problems.some((p) => p.id === prev) ? prev : data.problems[0]?.id || ""
      );
      setCodeByProblem((prev) => {
        const next = { ...prev };
        for (const p of data.problems) {
          if (next[p.id] === undefined) {
            const prevSub = data.submissions.find((s) => s.problem_id === p.id);
            next[p.id] = prevSub ? prevSub.source_code : p.starter_code || "";
          }
        }
        return next;
      });
    } catch {
      if (epoch !== loadEpochRef.current) return;
      setError("Round 2 assessment not found for your Candidate account.");
    } finally {
      if (epoch === loadEpochRef.current) setLoading(false);
    }
  }, [attemptId]);

  useEffect(() => {
    void loadAttempt();
  }, [loadAttempt]);

  // Countdown timer when in_progress
  useEffect(() => {
    if (!attempt || attempt.status !== "in_progress" || !attempt.expires_at) {
      setRemainingSeconds(null);
      return;
    }
    const updateClock = () => {
      const diff = Math.max(
        0,
        Math.floor((new Date(attempt.expires_at!).getTime() - Date.now()) / 1000)
      );
      setRemainingSeconds(diff);
    };
    updateClock();
    const timer = window.setInterval(updateClock, 1000);
    return () => window.clearInterval(timer);
  }, [attempt]);

  const sendIntegrityEvent = useCallback(
    async (eventType: "copy_paste" | "tab_switch" | "window_blur", details: string) => {
      if (!attempt || attempt.status !== "in_progress") return;
      try {
        const updated = await recordCandidateIntegrityEventApi(attempt.id, {
          event_type: eventType,
          problem_id: activeProbId,
          details,
        });
        setAttempt(updated);
      } catch {
        // Non-blocking telemetry
      }
    },
    [attempt, activeProbId]
  );

  // Monitor visibility/tab switches while Round 2 assessment is active
  useEffect(() => {
    if (!attempt || attempt.status !== "in_progress") return;
    const onVisibility = () => {
      if (document.hidden) {
        void sendIntegrityEvent("tab_switch", "Candidate switched browser tab or minimized window");
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => document.removeEventListener("visibilitychange", onVisibility);
  }, [attempt, sendIntegrityEvent]);

  const handleStart = async () => {
    if (!attempt || !rulesChecked) return;
    setStarting(true);
    setError(null);
    try {
      const started = await startCandidateAssessmentApi(attempt.id, true);
      setAttempt(started);
    } catch {
      setError("Unable to open Round 2 workspace. Please confirm instructions first.");
    } finally {
      setStarting(false);
    }
  };

  const handleRunSample = async () => {
    if (!attempt || !activeProblem) return;
    setRunningSample(true);
    setError(null);
    setNotice(null);
    try {
      const sub = await runCandidateSampleTestsApi(attempt.id, {
        problem_id: activeProblem.id,
        language: activeProblem.language,
        source_code: codeByProblem[activeProblem.id] || "",
      });
      setSampleRunByProblem((prev) => ({ ...prev, [activeProblem.id]: sub }));
      setNotice(
        `Sample run (${sub.execution_mode} sandbox): ${sub.passed_cases}/${sub.total_cases} cases passed (${sub.score_percent}%).`
      );
    } catch {
      setError("Unable to run sample tests in Judge0 sandbox.");
    } finally {
      setRunningSample(false);
    }
  };

  const handleSubmitAll = async () => {
    if (!attempt) return;
    setSubmitting(true);
    setError(null);
    setNotice(null);
    try {
      const solutions = attempt.problems.map((p) => ({
        problem_id: p.id,
        language: p.language,
        source_code: codeByProblem[p.id] ?? p.starter_code ?? "",
        project_summary: projectByProblem[p.id] ?? "",
      }));
      const completed = await submitCandidateAssessmentApi(attempt.id, solutions);
      setAttempt(completed);
      setNotice(
        `Submitted Round 2 assessment: ${completed.total_score}% (${completed.passed ? "PASSED" : "Below pass mark"}).`
      );
    } catch {
      setError("Failed to submit Round 2 solutions.");
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <div className="mx-auto max-w-4xl p-6 text-sm text-ink-secondary">
        Loading Round 2 Coding &amp; Practical Workspace...
      </div>
    );
  }

  if (!attempt) {
    return (
      <div className="mx-auto max-w-3xl p-6">
        <Card>
          <CardContent className="space-y-3 p-6">
            <p className="text-sm text-danger">{error || "Assessment unavailable."}</p>
            <Button variant="outline" size="sm" asChild>
              <Link to="/candidate">Back to Candidate Portal</Link>
            </Button>
          </CardContent>
        </Card>
      </div>
    );
  }

  const activeProblem = attempt.problems.find((p) => p.id === activeProbId) || attempt.problems[0] || null;
  const activeSampleRun = activeProblem ? sampleRunByProblem[activeProblem.id] : undefined;
  const isFinished = attempt.status === "passed" || attempt.status === "failed";

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="border-b border-border bg-surface">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-primary">
              Round 2 Coding &amp; Practical Test · {attempt.role_track_label}
            </p>
            <h1 className="text-base font-bold text-ink">{attempt.assessment_title}</h1>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {remainingSeconds !== null && attempt.status === "in_progress" && (
              <Badge variant="neutral">
                Time Left: {Math.floor(remainingSeconds / 60)}:
                {String(remainingSeconds % 60).padStart(2, "0")}
              </Badge>
            )}
            <Badge variant={attempt.passed ? "success" : attempt.status === "failed" ? "danger" : "primary"}>
              {attempt.status.toUpperCase()}
            </Badge>
            <Button variant="outline" size="sm" asChild>
              <Link to="/candidate">Candidate Home</Link>
            </Button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-5 px-4 py-6 sm:px-6">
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

        {/* Step 1: Instructions Gate before opening Monaco Editor */}
        {attempt.status === "invited" && (
          <Card>
            <CardHeader>
              <CardTitle>Round 2 Assessment Instructions</CardTitle>
              <CardDescription>
                {attempt.job_title} · Duration: {attempt.duration_minutes} minutes · Pass Mark:{" "}
                {attempt.pass_mark_percent}%
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4 text-xs text-ink-secondary">
              <p className="rounded-lg border border-border bg-canvas p-3 text-sm text-ink">
                {attempt.instructions}
              </p>
              <ul className="list-disc space-y-1 pl-5">
                <li>
                  Contains <strong>{attempt.problems.length}</strong> role-specific tasks across
                  coding, debugging, real-time problem solving, and practical project architecture.
                </li>
                <li>
                  Your code executes inside an isolated Judge0 sandbox container (never directly on
                  application servers).
                </li>
                <li>
                  Copy/paste actions and tab switches are logged, and submitted solutions are checked
                  for plagiarism against other submissions.
                </li>
              </ul>
              <label className="flex items-start gap-2 rounded-lg border border-border bg-canvas p-3 text-xs text-ink">
                <input
                  type="checkbox"
                  checked={rulesChecked}
                  onChange={(e) => setRulesChecked(e.target.checked)}
                  className="mt-0.5 h-4 w-4 accent-primary"
                />
                <span>
                  I accept the Round 2 assessment instructions, Judge0 sandbox policy, and code
                  integrity monitoring rules.
                </span>
              </label>
              <Button disabled={!rulesChecked || starting} onClick={() => void handleStart()}>
                {starting ? "Starting Workspace..." : "Accept Instructions & Open Workspace"}
              </Button>
            </CardContent>
          </Card>
        )}

        {/* Final Scorecard Banner after submission */}
        {isFinished && (
          <Card>
            <CardHeader>
              <CardTitle>
                Round 2 Completed: {attempt.total_score}% (
                {attempt.passed ? "PASSED ≥ 60%" : "Below Pass Mark"})
              </CardTitle>
              <CardDescription>{attempt.ai_evaluation_summary}</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
              {(attempt.ai_evidence_json?.tasks || []).map((t) => (
                <div key={t.problem_id} className="rounded-lg border border-border bg-canvas p-3">
                  <p className="font-semibold text-ink">{t.title}</p>
                  <p className="mt-0.5 text-ink-muted uppercase">{t.task_type}</p>
                  <p className="mt-1 text-base font-bold text-primary">{t.score_percent}%</p>
                </div>
              ))}
            </CardContent>
          </Card>
        )}

        {/* Step 2: Interactive Monaco Coding, Debugging, Real-Time & Project Workspace */}
        {attempt.status !== "invited" && activeProblem && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap gap-1.5" role="tablist" aria-label="Round 2 Tasks">
                {attempt.problems.map((p, idx) => (
                  <Button
                    key={p.id}
                    type="button"
                    role="tab"
                    aria-selected={p.id === activeProblem.id}
                    size="sm"
                    variant={p.id === activeProblem.id ? "default" : "outline"}
                    onClick={() => setActiveProbId(p.id)}
                    className="h-auto max-w-full whitespace-normal py-1.5 text-left"
                  >
                    {idx + 1}. {p.task_type_label}: {p.title}
                  </Button>
                ))}
              </div>
              <div className="flex items-center gap-2 text-xs text-ink-muted">
                <span>Copy/Paste: {attempt.copy_paste_count}</span>
                <span>·</span>
                <span>Tab Switches: {attempt.tab_switch_count}</span>
              </div>
            </div>

            <div className="grid gap-5 lg:grid-cols-5">
              {/* Left Column: Prompt + Sample Test Cases */}
              <Card className="min-w-0 lg:col-span-2">
                <CardHeader className="pb-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <Badge variant="primary">{activeProblem.task_type_label}</Badge>
                    <span className="text-xs font-semibold text-ink-muted">
                      {activeProblem.max_marks} Marks
                    </span>
                  </div>
                  <CardTitle className="mt-1 break-words text-base">{activeProblem.title}</CardTitle>
                </CardHeader>
                <CardContent className="space-y-4 text-xs">
                  <p className="whitespace-pre-wrap break-words text-ink-secondary">
                    {activeProblem.prompt}
                  </p>

                  {activeProblem.sample_test_cases.length > 0 && (
                    <div className="space-y-2 border-t border-border pt-3">
                      <p className="font-semibold text-ink">Visible Sample Test Cases</p>
                      {activeProblem.sample_test_cases.map((tc) => (
                        <div key={tc.id} className="overflow-x-auto rounded border border-border bg-canvas p-2.5">
                          <p className="font-semibold text-ink">{tc.label}</p>
                          <p className="mt-1 break-all font-mono text-[11px] text-ink-secondary">
                            Input: {tc.input_data || "(none)"}
                          </p>
                          <p className="break-all font-mono text-[11px] text-primary-deep">
                            Expected: {tc.expected_output}
                          </p>
                        </div>
                      ))}
                    </div>
                  )}
                </CardContent>
              </Card>

              {/* Right Column: Monaco Editor + Project Summary + Sample Run + Final Submit */}
              <div className="min-w-0 space-y-4 lg:col-span-3">
                <CodeEditorPane
                  language={activeProblem.language}
                  value={codeByProblem[activeProblem.id] ?? activeProblem.starter_code ?? ""}
                  readOnly={isFinished}
                  ariaLabel={`Code editor for ${activeProblem.title}`}
                  onChange={(val) =>
                    setCodeByProblem((prev) => ({ ...prev, [activeProblem.id]: val }))
                  }
                  onClipboardTelemetry={(kind) =>
                    void sendIntegrityEvent("copy_paste", `Candidate triggered ${kind} in editor`)
                  }
                />

                {activeProblem.task_type === "project" && (
                  <Card>
                    <CardContent className="space-y-2 p-4">
                      <Label htmlFor="project-summary">
                        Practical Project Architecture &amp; Deliverable Summary
                      </Label>
                      <Textarea
                        id="project-summary"
                        rows={4}
                        readOnly={isFinished}
                        value={projectByProblem[activeProblem.id] ?? ""}
                        onChange={(e) =>
                          setProjectByProblem((prev) => ({
                            ...prev,
                            [activeProblem.id]: e.target.value,
                          }))
                        }
                        placeholder="Describe your tenant-isolated architecture, API validation, DB indexes, and test strategy..."
                      />
                    </CardContent>
                  </Card>
                )}

                {activeSampleRun && (
                  <Card>
                    <CardHeader className="py-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <CardTitle className="text-sm">Sample Execution Output</CardTitle>
                        <Badge variant={Number(activeSampleRun.score_percent) >= 60 ? "success" : "warning"}>
                          {activeSampleRun.execution_mode.toUpperCase()} Sandbox ·{" "}
                          {activeSampleRun.passed_cases}/{activeSampleRun.total_cases} Passed
                        </Badge>
                      </div>
                    </CardHeader>
                    <CardContent className="space-y-2 pb-4 text-xs">
                      {activeSampleRun.execution_results.map((er) => (
                        <div
                          key={er.id}
                          className="flex flex-wrap items-center justify-between gap-2 rounded border border-border bg-canvas px-3 py-2"
                        >
                          <div>
                            <span className="font-semibold text-ink">{er.case_label}</span>
                            {er.stdout && (
                              <span className="ml-2 font-mono text-[11px] text-ink-secondary">
                                stdout: {er.stdout}
                              </span>
                            )}
                            {er.compile_output && (
                              <p className="text-[11px] text-danger">{er.compile_output}</p>
                            )}
                            {er.stderr && <p className="text-[11px] text-danger">{er.stderr}</p>}
                          </div>
                          <Badge variant={er.passed ? "success" : "danger"}>
                            {er.status_description}
                          </Badge>
                        </div>
                      ))}
                    </CardContent>
                  </Card>
                )}

                {!isFinished && (
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    {activeProblem.task_type !== "project" ? (
                      <Button
                        type="button"
                        variant="outline"
                        disabled={runningSample}
                        onClick={() => void handleRunSample()}
                      >
                        {runningSample ? "Running in Judge0..." : "Run Sample Tests"}
                      </Button>
                    ) : (
                      <span className="text-xs text-ink-muted">
                        Project task graded via shared AI rubric on final submission.
                      </span>
                    )}
                    <Button
                      type="button"
                      disabled={submitting}
                      onClick={() => void handleSubmitAll()}
                    >
                      {submitting ? "Scoring All Cases..." : "Submit Round 2 Assessment"}
                    </Button>
                  </div>
                )}
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
