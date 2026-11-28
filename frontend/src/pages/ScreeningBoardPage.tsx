import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  compareJobScreeningApi,
  fetchAiEvaluationsApi,
  fetchFlaggedScreeningApi,
  fetchJobScreeningApi,
  fetchJobsApi,
  overrideScreeningApi,
  screenJobBatchApi,
  type AIEvaluationRecord,
  type JobRecord,
  type ScreeningOutcomeValue,
  type ScreeningResultRecord,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

const STAGE_COLUMNS: {
  key: ScreeningOutcomeValue;
  title: string;
  subtitle: string;
  badgeVariant: "success" | "warning" | "neutral" | "danger";
}[] = [
  {
    key: "shortlisted",
    title: "Shortlisted",
    subtitle: "Meets or exceeds job shortlist cutoff",
    badgeVariant: "success",
  },
  {
    key: "recruiter_review",
    title: "Recruiter Review",
    subtitle: "Review band (40% to cutoff) / flagged",
    badgeVariant: "warning",
  },
  {
    key: "not_qualified",
    title: "Not Qualified (< 40%)",
    subtitle: "Below qualification floor",
    badgeVariant: "neutral",
  },
  {
    key: "rejected",
    title: "Rejected",
    subtitle: "Explicitly rejected with audit reason",
    badgeVariant: "danger",
  },
];

export function ScreeningBoardPage() {
  const { jobId: paramJobId } = useParams();
  const { hasPermission } = useAuth();
  const canScreenBatch = hasPermission("candidates.update");
  const canOverride = hasPermission("screening.override");

  const [tab, setTab] = useState<"board" | "flagged" | "usage">("board");
  const [jobs, setJobs] = useState<JobRecord[]>([]);
  const [selectedJobId, setSelectedJobId] = useState<string>(paramJobId || "");
  const [cards, setCards] = useState<ScreeningResultRecord[]>([]);
  const [flaggedCards, setFlaggedCards] = useState<ScreeningResultRecord[]>([]);
  const [aiEvaluations, setAiEvaluations] = useState<AIEvaluationRecord[]>([]);
  const [selectedCompareIds, setSelectedCompareIds] = useState<string[]>([]);
  const [comparedCards, setComparedCards] = useState<ScreeningResultRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [screeningBusy, setScreeningBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Drag & Drop + Override-with-Reason modal/panel state
  const [draggingId, setDraggingId] = useState<string | null>(null);
  const [overrideCard, setOverrideCard] = useState<ScreeningResultRecord | null>(null);
  const [overrideTarget, setOverrideTarget] = useState<ScreeningOutcomeValue>("shortlisted");
  const [overrideReason, setOverrideReason] = useState("");
  const [overrideError, setOverrideError] = useState<string | null>(null);
  const [overrideBusy, setOverrideBusy] = useState(false);

  const selectedJob = jobs.find((j) => j.id === selectedJobId) || null;

  const loadJobsAndTelemetry = useCallback(async () => {
    setError(null);
    try {
      const [jobList, flaggedList, evalList] = await Promise.all([
        fetchJobsApi(),
        fetchFlaggedScreeningApi(),
        fetchAiEvaluationsApi(),
      ]);
      setJobs(jobList);
      setFlaggedCards(flaggedList);
      setAiEvaluations(evalList);
      setSelectedJobId((prev) => prev || paramJobId || jobList[0]?.id || "");
    } catch {
      setError("Failed to load jobs or screening permissions.");
    }
  }, [paramJobId]);

  const loadJobCards = useCallback(async (jId: string) => {
    if (!jId) {
      setCards([]);
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await fetchJobScreeningApi(jId);
      setCards(res);
    } catch {
      setError("Failed to load AI screening results for selected job.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadJobsAndTelemetry();
  }, [loadJobsAndTelemetry]);

  useEffect(() => {
    if (selectedJobId) {
      void loadJobCards(selectedJobId);
      setSelectedCompareIds([]);
      setComparedCards([]);
    }
  }, [selectedJobId, loadJobCards]);

  const handleScreenAll = async () => {
    if (!selectedJobId) return;
    setScreeningBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await screenJobBatchApi(selectedJobId);
      setCards(updated);
      const [flaggedList, evalList] = await Promise.all([
        fetchFlaggedScreeningApi(),
        fetchAiEvaluationsApi(),
      ]);
      setFlaggedCards(flaggedList);
      setAiEvaluations(evalList);
      setNotice(`Screened ${updated.length} application(s) via Shared AI Gateway.`);
    } catch {
      setError("Unable to execute batch screening.");
    } finally {
      setScreeningBusy(false);
    }
  };

  const openOverrideDialog = (
    card: ScreeningResultRecord,
    target: ScreeningOutcomeValue = card.final_outcome
  ) => {
    setOverrideCard(card);
    setOverrideTarget(target);
    setOverrideReason("");
    setOverrideError(null);
  };

  const handleOverrideSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!overrideCard) return;
    if (!overrideReason.trim()) {
      setOverrideError("Written reason is mandatory before saving an override.");
      return;
    }
    setOverrideBusy(true);
    setOverrideError(null);
    setNotice(null);
    try {
      const updated = await overrideScreeningApi(overrideCard.id, {
        target_outcome: overrideTarget,
        reason: overrideReason.trim(),
      });
      setCards((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
      setFlaggedCards((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
      setOverrideCard(null);
      setNotice(
        `Decision updated to "${updated.final_outcome}" with audit log entry (${updated.candidate_name}).`
      );
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail ||
        "Override failed. Check permissions and written reason.";
      setOverrideError(typeof detail === "string" ? detail : JSON.stringify(detail));
    } finally {
      setOverrideBusy(false);
    }
  };

  const handleCompareToggle = (screeningId: string) => {
    setSelectedCompareIds((prev) =>
      prev.includes(screeningId)
        ? prev.filter((id) => id !== screeningId)
        : prev.length < 4
          ? [...prev, screeningId]
          : prev
    );
  };

  const handleRunCompare = async () => {
    if (!selectedJobId || selectedCompareIds.length < 2) return;
    setError(null);
    try {
      const res = await compareJobScreeningApi(selectedJobId, selectedCompareIds);
      setComparedCards(res);
    } catch {
      setError("Unable to load comparison matrix.");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-primary">
            M3 Shared AI Gateway · Evidence-Backed Screening
          </p>
          <h1 className="text-xl font-bold text-ink">AI Resume Screening &amp; Shortlist Board</h1>
          <p className="text-sm text-ink-secondary">
            40% Skills · 25% Experience · 15% Projects · 10% Qualification · 10% Other. Protected
            attributes stripped prior to scoring.
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            variant={tab === "board" ? "default" : "outline"}
            onClick={() => setTab("board")}
          >
            Shortlist Board
          </Button>
          <Button
            size="sm"
            variant={tab === "flagged" ? "default" : "outline"}
            onClick={() => setTab("flagged")}
          >
            Fake / Flagged CVs ({flaggedCards.length})
          </Button>
          <Button
            size="sm"
            variant={tab === "usage" ? "default" : "outline"}
            onClick={() => setTab("usage")}
          >
            AI Cost Ledger ({aiEvaluations.length})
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

      {tab === "board" && (
        <>
          <Card>
            <CardContent className="flex flex-col justify-between gap-3 p-4 sm:flex-row sm:items-center">
              <div className="flex min-w-0 flex-1 flex-wrap items-center gap-3">
                <Label htmlFor="screening-job-select" className="text-xs font-semibold">
                  Job Requisition:
                </Label>
                <select
                  id="screening-job-select"
                  value={selectedJobId}
                  onChange={(e) => setSelectedJobId(e.target.value)}
                  className="h-9 w-full min-w-0 max-w-full rounded-md border border-border bg-surface px-3 text-sm text-ink focus:border-primary focus:outline-none sm:w-auto"
                >
                  {jobs.map((j) => (
                    <option key={j.id} value={j.id}>
                      {j.title} ({j.status})
                    </option>
                  ))}
                </select>
                {selectedJob?.blind_screening_enabled && (
                  <Badge variant="warning">Blind Screening Enabled</Badge>
                )}
              </div>

              <div className="flex flex-wrap gap-2">
                {selectedCompareIds.length >= 2 && (
                  <Button size="sm" variant="outline" onClick={() => void handleRunCompare()}>
                    Compare Selected ({selectedCompareIds.length})
                  </Button>
                )}
                {canScreenBatch && selectedJobId && (
                  <Button
                    size="sm"
                    disabled={screeningBusy}
                    onClick={() => void handleScreenAll()}
                  >
                    <i className="bi bi-cpu" aria-hidden="true" />
                    {screeningBusy ? "Screening..." : "Screen All Applications"}
                  </Button>
                )}
              </div>
            </CardContent>
          </Card>

          {comparedCards.length >= 2 && (
            <Card className="border-primary-border">
              <CardHeader className="pb-3">
                <div className="flex items-center justify-between gap-2">
                  <CardTitle className="text-base">Side-by-Side Candidate Comparison</CardTitle>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => setComparedCards([])}
                  >
                    Close Comparison
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="overflow-x-auto">
                <table className="w-full min-w-[640px] text-left text-xs">
                  <thead>
                    <tr className="border-b border-border text-ink-secondary">
                      <th className="py-2 pr-3 font-semibold">Metric</th>
                      {comparedCards.map((c) => (
                        <th key={c.id} className="py-2 pr-3 font-bold text-ink">
                          {c.candidate_name}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    <tr>
                      <td className="py-2 pr-3 font-medium text-ink-secondary">Match Score</td>
                      {comparedCards.map((c) => (
                        <td key={c.id} className="py-2 pr-3 font-bold text-primary">
                          {c.match_score}% ({c.final_outcome})
                        </td>
                      ))}
                    </tr>
                    <tr>
                      <td className="py-2 pr-3 font-medium text-ink-secondary">Matched Skills</td>
                      {comparedCards.map((c) => (
                        <td key={c.id} className="py-2 pr-3">
                          {c.matched_skills_json.join(", ") || "None"}
                        </td>
                      ))}
                    </tr>
                    <tr>
                      <td className="py-2 pr-3 font-medium text-ink-secondary">Missing Skills</td>
                      {comparedCards.map((c) => (
                        <td key={c.id} className="py-2 pr-3 text-amber-800">
                          {c.missing_skills_json.join(", ") || "None"}
                        </td>
                      ))}
                    </tr>
                    <tr>
                      <td className="py-2 pr-3 font-medium text-ink-secondary">Experience Gap</td>
                      {comparedCards.map((c) => (
                        <td key={c.id} className="py-2 pr-3">
                          {c.candidate_experience_years} yrs (gap {c.experience_gap_years} yrs)
                        </td>
                      ))}
                    </tr>
                    <tr>
                      <td className="py-2 pr-3 font-medium text-ink-secondary">College</td>
                      {comparedCards.map((c) => (
                        <td key={c.id} className="py-2 pr-3">
                          {c.college_name || "Not specified"}
                        </td>
                      ))}
                    </tr>
                    <tr>
                      <td className="py-2 pr-3 font-medium text-ink-secondary">CV Integrity Flags</td>
                      {comparedCards.map((c) => (
                        <td key={c.id} className="py-2 pr-3">
                          {c.fake_cv_flagged
                            ? c.fake_cv_flags_json.map((f) => f.flag_type).join(", ")
                            : "Clean"}
                        </td>
                      ))}
                    </tr>
                  </tbody>
                </table>
              </CardContent>
            </Card>
          )}

          {overrideCard && (
            <Card className="border-primary bg-primary-pale/30">
              <CardHeader className="pb-2">
                <CardTitle className="text-base">
                  Override Screening Decision — {overrideCard.candidate_name}
                </CardTitle>
                <CardDescription>
                  Human override is mandatory for AI recommendations and is permanently saved to the
                  company audit log.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form onSubmit={(e) => void handleOverrideSubmit(e)} className="space-y-3 text-xs">
                  {overrideError && (
                    <div role="alert" className="rounded border border-red-200 bg-red-50 px-3 py-2 text-danger">
                      {overrideError}
                    </div>
                  )}
                  <div className="grid gap-3 sm:grid-cols-2">
                    <div className="space-y-1">
                      <Label htmlFor="override-outcome">New Decision</Label>
                      <select
                        id="override-outcome"
                        value={overrideTarget}
                        onChange={(e) => setOverrideTarget(e.target.value as ScreeningOutcomeValue)}
                        className="h-9 w-full rounded-md border border-border bg-surface px-3 text-sm text-ink"
                      >
                        <option value="shortlisted">Shortlisted</option>
                        <option value="recruiter_review">Recruiter Review</option>
                        <option value="not_qualified">Not Qualified</option>
                        <option value="rejected">Rejected</option>
                      </select>
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="override-reason">Written Override Reason (Required)</Label>
                      <Textarea
                        id="override-reason"
                        rows={2}
                        value={overrideReason}
                        onChange={(e) => setOverrideReason(e.target.value)}
                        placeholder="State evidence-based human judgment for overriding AI result..."
                      />
                    </div>
                  </div>
                  <div className="flex justify-end gap-2">
                    <Button
                      size="sm"
                      type="button"
                      variant="outline"
                      onClick={() => setOverrideCard(null)}
                    >
                      Cancel
                    </Button>
                    <Button size="sm" type="submit" disabled={overrideBusy}>
                      {overrideBusy ? "Saving..." : "Confirm Override"}
                    </Button>
                  </div>
                </form>
              </CardContent>
            </Card>
          )}

          {loading ? (
            <p className="text-sm text-ink-muted">Loading screening cards...</p>
          ) : (
            <div className="grid gap-4 lg:grid-cols-4">
              {STAGE_COLUMNS.map((col) => {
                const colCards = cards.filter((c) => c.final_outcome === col.key);
                return (
                  <div
                    key={col.key}
                    onDragOver={(e) => e.preventDefault()}
                    onDrop={() => {
                      const moved = cards.find((c) => c.id === draggingId);
                      setDraggingId(null);
                      if (moved && moved.final_outcome !== col.key && canOverride) {
                        openOverrideDialog(moved, col.key);
                      }
                    }}
                    className="flex flex-col rounded-xl border border-border bg-surface p-3"
                  >
                    <div className="mb-3 flex items-center justify-between gap-2 border-b border-border pb-2">
                      <div>
                        <p className="text-xs font-bold text-ink">{col.title}</p>
                        <p className="text-[11px] text-ink-muted">{col.subtitle}</p>
                      </div>
                      <Badge variant={col.badgeVariant}>{colCards.length}</Badge>
                    </div>

                    <div className="space-y-3">
                      {colCards.length === 0 ? (
                        <p className="py-6 text-center text-xs text-ink-muted">No candidates here</p>
                      ) : (
                        colCards.map((card) => (
                          <div
                            key={card.id}
                            draggable={canOverride}
                            onDragStart={() => setDraggingId(card.id)}
                            className="space-y-2 rounded-lg border border-primary-border/60 bg-canvas p-3 text-xs"
                          >
                            <div className="flex items-start justify-between gap-2">
                              <div className="min-w-0">
                                <Link
                                  to={`/app/candidates/${card.candidate_id}`}
                                  className="block truncate font-bold text-primary hover:underline"
                                >
                                  {card.candidate_name}
                                </Link>
                                <p className="truncate text-[11px] text-ink-secondary">
                                  {card.candidate_email}
                                </p>
                              </div>
                              <Badge variant={card.match_score >= 60 ? "success" : "warning"}>
                                {card.match_score}%
                              </Badge>
                            </div>

                            {card.blind_redacted && (
                              <p className="rounded bg-amber-50 px-2 py-1 text-[11px] text-amber-800">
                                Blind Mode: Name &amp; College Hidden Until Shortlisted
                              </p>
                            )}

                            {card.fake_cv_flagged && (
                              <Badge variant="danger">
                                Flagged ({card.fake_cv_flags_json.length} issue)
                              </Badge>
                            )}

                            <p className="text-[11px] text-ink-secondary">{card.reason_summary}</p>

                            <div className="flex flex-wrap gap-1">
                              {card.matched_skills_json.map((s) => (
                                <span
                                  key={s}
                                  className="rounded bg-emerald-50 px-1.5 py-0.5 text-[10px] font-medium text-emerald-700"
                                >
                                  +{s}
                                </span>
                              ))}
                              {card.missing_skills_json.map((s) => (
                                <span
                                  key={s}
                                  className="rounded bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-amber-800"
                                >
                                  -{s}
                                </span>
                              ))}
                            </div>

                            {card.evidence_lines_json.length > 0 && (
                              <div className="rounded border border-border bg-surface p-2 text-[10px] text-ink-muted">
                                <p className="font-semibold text-ink">CV Evidence:</p>
                                <p className="line-clamp-2">
                                  [L{card.evidence_lines_json[0].line_no}]{" "}
                                  {card.evidence_lines_json[0].text}
                                </p>
                              </div>
                            )}

                            {card.override_reason && (
                              <p className="text-[11px] italic text-primary-deep">
                                Override ({card.overridden_by_email}): {card.override_reason}
                              </p>
                            )}

                            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-2">
                              <label className="flex items-center gap-1.5 text-[11px] text-ink-secondary">
                                <input
                                  type="checkbox"
                                  checked={selectedCompareIds.includes(card.id)}
                                  onChange={() => handleCompareToggle(card.id)}
                                  className="accent-primary"
                                />
                                Compare
                              </label>
                              {canOverride && (
                                <Button
                                  size="sm"
                                  variant="outline"
                                  onClick={() => openOverrideDialog(card)}
                                >
                                  Override
                                </Button>
                              )}
                            </div>
                          </div>
                        ))
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </>
      )}

      {tab === "flagged" && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Fake / Copied / Anomalous CV Review Queue</CardTitle>
            <CardDescription>
              Copied CVs, impossible work dates, overlapping concurrent roles, and prompt-injection
              attempts require human review before rejection.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {flaggedCards.length === 0 ? (
              <p className="text-sm text-ink-muted">No anomalous or copied CVs flagged currently.</p>
            ) : (
              flaggedCards.map((item) => (
                <div
                  key={item.id}
                  className="rounded-lg border border-red-200 bg-canvas p-4 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="font-bold text-ink">
                        {item.candidate_name} · {item.job_title}
                      </p>
                      <p className="text-ink-secondary">
                        Score: {item.match_score}% · Outcome: <strong>{item.final_outcome}</strong>
                      </p>
                    </div>
                    {canOverride && (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => {
                          setTab("board");
                          openOverrideDialog(item);
                        }}
                      >
                        Review &amp; Decide
                      </Button>
                    )}
                  </div>
                  <ul className="mt-2 space-y-1 text-red-700">
                    {item.fake_cv_flags_json.map((flag, i) => (
                      <li key={`${flag.flag_type}-${i}`}>
                        <strong>[{flag.severity.toUpperCase()}] {flag.flag_type}:</strong>{" "}
                        {flag.details}
                      </li>
                    ))}
                  </ul>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      )}

      {tab === "usage" && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Shared AI Gateway Evaluation &amp; Cost Ledger</CardTitle>
            <CardDescription>
              Every resume screening and embedding invocation logged per company tenant.
            </CardDescription>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-left text-xs">
              <thead>
                <tr className="border-b border-border text-ink-secondary">
                  <th className="py-2 pr-3 font-semibold">Module / Op</th>
                  <th className="py-2 pr-3 font-semibold">Mode &amp; Model</th>
                  <th className="py-2 pr-3 font-semibold">Score</th>
                  <th className="py-2 pr-3 font-semibold">Tokens</th>
                  <th className="py-2 font-semibold">Est. Cost (INR)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {aiEvaluations.map((ev) => (
                  <tr key={ev.id}>
                    <td className="py-2.5 pr-3 font-medium text-ink">
                      {ev.module}.{ev.operation}
                    </td>
                    <td className="py-2.5 pr-3">
                      <Badge variant={ev.adapter_mode === "live" ? "success" : "neutral"}>
                        {ev.adapter_mode}
                      </Badge>{" "}
                      <span className="text-ink-secondary">{ev.model_version}</span>
                    </td>
                    <td className="py-2.5 pr-3">{ev.score !== null ? `${ev.score}%` : "-"}</td>
                    <td className="py-2.5 pr-3">
                      {ev.prompt_tokens} in / {ev.completion_tokens} out
                    </td>
                    <td className="py-2.5 font-mono">Rs. {ev.estimated_cost_inr}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
