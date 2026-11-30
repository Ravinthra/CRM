import { useCallback, useEffect, useState, type FormEvent } from "react";

import { BlurFade } from "@/components/magicui/blur-fade";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  downloadProctoringEvidenceBlobApi,
  fetchProctoringAttemptsApi,
  reviewProctoringAttemptApi,
  type IntegrityReviewStatusValue,
  type TestAttemptStaffRecord,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";

const REVIEW_BADGE: Record<IntegrityReviewStatusValue, "neutral" | "warning" | "success" | "danger"> = {
  not_required: "neutral",
  pending_review: "warning",
  cleared_valid: "success",
  malpractice_rejected: "danger",
};

export function ProctoringReviewPage() {
  const { hasPermission } = useAuth();
  const canReview = hasPermission("proctoring.review");

  const [flaggedOnly, setFlaggedOnly] = useState(true);
  const [attempts, setAttempts] = useState<TestAttemptStaffRecord[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [decision, setDecision] = useState<"valid" | "malpractice">("valid");
  const [reason, setReason] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [previewMime, setPreviewMime] = useState<string>("image/png");
  const [previewLabel, setPreviewLabel] = useState<string>("");

  const loadAttempts = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await fetchProctoringAttemptsApi({
        flagged_only: flaggedOnly || undefined,
      });
      setAttempts(list);
      setSelectedId((prev) => (prev && list.some((a) => a.id === prev) ? prev : list[0]?.id || ""));
    } catch {
      setError("Unable to load aptitude attempts and proctoring logs.");
    } finally {
      setLoading(false);
    }
  }, [flaggedOnly]);

  useEffect(() => {
    void loadAttempts();
  }, [loadAttempts]);

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  const selected = attempts.find((a) => a.id === selectedId) || null;

  const handleViewEvidence = async (violationId: string, label: string) => {
    setError(null);
    try {
      const blob = await downloadProctoringEvidenceBlobApi(violationId);
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      const nextUrl = URL.createObjectURL(blob);
      setPreviewUrl(nextUrl);
      setPreviewMime(blob.type || "image/png");
      setPreviewLabel(label);
    } catch {
      setError("Failed to load authorized private proctoring clip/screenshot.");
    }
  };

  const handleSubmitReview = async (e: FormEvent) => {
    e.preventDefault();
    if (!selected) return;
    setError(null);
    setNotice(null);
    if (!reason.trim()) {
      setError("Written reason is mandatory before saving a Valid or Malpractice decision.");
      return;
    }
    setSubmitting(true);
    try {
      const updated = await reviewProctoringAttemptApi(selected.id, {
        decision,
        reason: reason.trim(),
      });
      setAttempts((prev) => prev.map((a) => (a.id === updated.id ? updated : a)));
      setReason("");
      setNotice(
        `Integrity decision '${decision.toUpperCase()}' saved for ${updated.candidate_name} -> Application status: ${updated.application_status}.`
      );
    } catch {
      setError("Could not save proctoring review decision.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <BlurFade delay={0.02}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-primary">
              M4 Proctoring &amp; Integrity Review
            </p>
            <h1 className="text-xl font-bold text-ink">Aptitude Reports &amp; Flagged Reviews</h1>
            <p className="text-sm text-ink-secondary">
              Review test scores alongside integrity score (/100), timestamps, 10s clips/screenshots,
              and record human Valid or Malpractice decisions with written reason.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button
              size="sm"
              variant={flaggedOnly ? "default" : "outline"}
              onClick={() => setFlaggedOnly(true)}
            >
              Flagged Only
            </Button>
            <Button
              size="sm"
              variant={!flaggedOnly ? "default" : "outline"}
              onClick={() => setFlaggedOnly(false)}
            >
              All Attempts
            </Button>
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

      <div className="grid gap-5 lg:grid-cols-12">
        <Card className="lg:col-span-5">
          <CardHeader>
            <CardTitle className="text-base">Aptitude Attempts Queue</CardTitle>
            <CardDescription>
              Flagged or frozen attempts require human review before rejection.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-2.5">
            {loading ? (
              <p className="text-xs text-ink-muted">Loading attempts...</p>
            ) : attempts.length === 0 ? (
              <p className="text-xs text-ink-muted">No matching aptitude attempts found.</p>
            ) : (
              attempts.map((a) => (
                <button
                  key={a.id}
                  type="button"
                  onClick={() => {
                    setSelectedId(a.id);
                    if (previewUrl) {
                      URL.revokeObjectURL(previewUrl);
                      setPreviewUrl(null);
                    }
                  }}
                  className={cn(
                    "w-full rounded-lg border p-3 text-left transition-colors",
                    a.id === selectedId
                      ? "border-primary bg-primary-pale/70"
                      : "border-border bg-canvas hover:border-primary-border"
                  )}
                >
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <span className="text-xs font-semibold text-ink">{a.candidate_name}</span>
                    <Badge variant={REVIEW_BADGE[a.integrity_review_status]}>
                      {a.integrity_review_status}
                    </Badge>
                  </div>
                  <p className="mt-1 text-[11px] text-ink-secondary">
                    {a.test_title} · Status: <code>{a.status}</code>
                  </p>
                  <div className="mt-2 flex flex-wrap gap-2 text-[11px]">
                    <span className="rounded bg-surface px-2 py-0.5 font-semibold text-primary-deep">
                      Score: {a.score_percentage}%
                    </span>
                    <span className="rounded bg-surface px-2 py-0.5 font-semibold text-ink">
                      Integrity: {a.integrity_score}/100 ({a.violation_count} violations)
                    </span>
                  </div>
                </button>
              ))
            )}
          </CardContent>
        </Card>

        <Card className="lg:col-span-7">
          <CardHeader>
            <CardTitle className="text-base">
              {selected ? `${selected.candidate_name} — Detailed Report` : "Attempt Details"}
            </CardTitle>
            <CardDescription>
              {selected
                ? `${selected.job_title} · App status: ${selected.application_status}`
                : "Select an aptitude attempt to inspect question metrics and violation evidence."}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {selected ? (
              <>
                <div className="grid gap-3 rounded-lg border border-border bg-canvas p-3 text-xs sm:grid-cols-4">
                  <div>
                    <p className="text-ink-muted">Test Score</p>
                    <p className="text-base font-bold text-primary-deep">
                      {selected.score_percentage}%
                    </p>
                  </div>
                  <div>
                    <p className="text-ink-muted">Integrity Score</p>
                    <p className="text-base font-bold text-ink">{selected.integrity_score}/100</p>
                  </div>
                  <div>
                    <p className="text-ink-muted">Answers (C / W / S)</p>
                    <p className="text-sm font-semibold text-ink">
                      {selected.correct_count} / {selected.wrong_count} / {selected.skipped_count}
                    </p>
                  </div>
                  <div>
                    <p className="text-ink-muted">Time Spent</p>
                    <p className="text-sm font-semibold text-ink">{selected.total_time_seconds}s</p>
                  </div>
                </div>

                <div className="space-y-2">
                  <h2 className="text-xs font-semibold uppercase tracking-wide text-ink-secondary">
                    Violation Timeline ({selected.violations.length})
                  </h2>
                  {selected.violations.length === 0 ? (
                    <p className="rounded border border-border bg-canvas p-3 text-xs text-ink-muted">
                      Zero proctoring violations recorded.
                    </p>
                  ) : (
                    <ul className="space-y-2">
                      {selected.violations.map((v) => (
                        <li
                          key={v.id}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-canvas p-2.5 text-xs"
                        >
                          <div className="min-w-0">
                            <p className="font-semibold text-ink">
                              Strike #{v.strike_number}: {v.violation_type} (-{v.points_deducted}{" "}
                              pts)
                              {v.is_eye_gaze_only && (
                                <Badge variant="warning" className="ml-2">
                                  Eye Gaze Only
                                </Badge>
                              )}
                            </p>
                            <p className="text-[11px] text-ink-muted">
                              {new Date(v.occurred_at).toLocaleString()} · {v.details || v.evidence_type}
                            </p>
                          </div>
                          {v.has_evidence && (
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() =>
                                void handleViewEvidence(
                                  v.id,
                                  `Strike #${v.strike_number}: ${v.violation_type}`
                                )
                              }
                            >
                              View {v.evidence_type === "clip_10s" ? "10s Clip" : "Screenshot"}
                            </Button>
                          )}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                {previewUrl && (
                  <div className="rounded-lg border border-primary-border bg-primary-pale/30 p-3 text-xs">
                    <p className="mb-2 font-semibold text-primary-deep">{previewLabel}</p>
                    {previewMime.startsWith("video/") ? (
                      <video src={previewUrl} controls className="max-h-60 w-full rounded" />
                    ) : (
                      <img
                        src={previewUrl}
                        alt={previewLabel}
                        className="max-h-60 rounded border border-border object-contain"
                      />
                    )}
                  </div>
                )}

                {selected.review_decision_reason && (
                  <div className="rounded-lg border border-border bg-canvas p-3 text-xs">
                    <p className="font-semibold text-ink">
                      Reviewed by {selected.reviewed_by_email || "Staff"} (
                      {selected.integrity_review_status})
                    </p>
                    <p className="mt-1 text-ink-secondary">{selected.review_decision_reason}</p>
                  </div>
                )}

                {canReview && (
                  <form
                    onSubmit={(e) => void handleSubmitReview(e)}
                    className="space-y-3 rounded-lg border border-primary-border bg-surface p-3.5 text-xs"
                  >
                    <h3 className="font-semibold text-primary-deep">
                      Recruiter Integrity Review Decision
                    </h3>
                    <div className="space-y-1">
                      <Label htmlFor="review-decision">Decision</Label>
                      <select
                        id="review-decision"
                        value={decision}
                        onChange={(e) => setDecision(e.target.value as "valid" | "malpractice")}
                        className="h-9 w-full rounded-md border border-border bg-surface px-2.5 text-xs text-ink"
                      >
                        <option value="valid">Valid — Clear integrity &amp; grade score</option>
                        <option value="malpractice">
                          Malpractice — Reject attempt with reason
                        </option>
                      </select>
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="review-reason">Written Reason (Mandatory)</Label>
                      <Textarea
                        id="review-reason"
                        rows={2}
                        value={reason}
                        onChange={(e) => setReason(e.target.value)}
                        placeholder="State objective evidence from violation clips/timeline..."
                      />
                    </div>
                    <Button type="submit" size="sm" disabled={submitting}>
                      {submitting ? "Saving Decision..." : "Save Integrity Decision"}
                    </Button>
                  </form>
                )}
              </>
            ) : (
              <p className="text-xs text-ink-muted">No attempt selected.</p>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
