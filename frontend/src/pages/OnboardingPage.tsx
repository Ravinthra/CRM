import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { BlurFade } from "@/components/magicui/blur-fade";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  confirmJoiningApi,
  downloadOnboardingDocApi,
  fetchOnboardingQueueApi,
  reviewOnboardingDocApi,
  sendJoiningRemindersApi,
  type JoiningStatusValue,
  type NextBestCandidateRecord,
  type OnboardingDocStatusValue,
  type OnboardingDocumentRecord,
  type OnboardingRecordItem,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { triggerBlobDownload } from "@/lib/utils";

function docStatusVariant(
  status: OnboardingDocStatusValue
): "primary" | "success" | "warning" | "danger" | "neutral" {
  switch (status) {
    case "verified":
      return "success";
    case "uploaded":
      return "primary";
    case "rejected":
      return "danger";
    default:
      return "neutral";
  }
}

function joiningStatusVariant(
  status: JoiningStatusValue
): "primary" | "success" | "warning" | "danger" | "neutral" {
  switch (status) {
    case "joined":
      return "success";
    case "not_joined":
      return "danger";
    case "reminder_sent":
      return "primary";
    default:
      return "warning";
  }
}

export function OnboardingPage() {
  const { hasPermission } = useAuth();
  const canVerifyDocs = hasPermission("onboarding.update");
  const canConfirmJoining = hasPermission("onboarding.approve");

  const [records, setRecords] = useState<OnboardingRecordItem[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [reasonsByDoc, setReasonsByDoc] = useState<Record<string, string>>({});
  const [joiningNotes, setJoiningNotes] = useState("");
  const [suggestions, setSuggestions] = useState<NextBestCandidateRecord[]>([]);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const epochRef = useRef(0);

  const loadData = useCallback(async () => {
    const epoch = ++epochRef.current;
    setLoading(true);
    setError(null);
    try {
      const list = await fetchOnboardingQueueApi();
      if (epoch !== epochRef.current) return;
      setRecords(list);
      if (list.length > 0) {
        setSelectedId((prev) => prev || list[0].id);
      }
    } catch {
      if (epoch !== epochRef.current) return;
      setError("Unable to load onboarding queue.");
    } finally {
      if (epoch === epochRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const selectedRecord = useMemo(
    () => records.find((r) => r.id === selectedId) || records[0] || null,
    [records, selectedId]
  );

  const handleSendJoiningReminders = async () => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await sendJoiningRemindersApi();
      setNotice(`Dispatched joining reminders for ${res.reminded_count} upcoming joiner(s).`);
      await loadData();
    } catch {
      setError("Failed to trigger joining reminders.");
    } finally {
      setBusy(false);
    }
  };

  const handleDownloadDoc = async (doc: OnboardingDocumentRecord) => {
    setError(null);
    try {
      const blob = await downloadOnboardingDocApi(doc.id);
      triggerBlobDownload(blob, doc.original_filename || `${doc.doc_type}.pdf`);
    } catch {
      setError("Unable to download document file (not uploaded yet or permission denied).");
    }
  };

  const handleReviewDoc = async (
    doc: OnboardingDocumentRecord,
    decision: "verified" | "rejected"
  ) => {
    const reason = (reasonsByDoc[doc.id] || "").trim();
    if (decision === "rejected" && !reason) {
      setError(`Written rejection reason is mandatory before rejecting ${doc.doc_type_label}.`);
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updatedDoc = await reviewOnboardingDocApi(doc.id, { decision, reason });
      setRecords((prev) =>
        prev.map((rec) =>
          rec.id !== selectedRecord?.id
            ? rec
            : {
                ...rec,
                documents: rec.documents.map((d) => (d.id === updatedDoc.id ? updatedDoc : d)),
              }
        )
      );
      setNotice(`${updatedDoc.doc_type_label} marked ${updatedDoc.status}.`);
    } catch {
      setError("Document verification update failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmJoining = async (joining_status: "joined" | "not_joined") => {
    if (!selectedRecord) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await confirmJoiningApi(selectedRecord.id, {
        joining_status,
        notes: joiningNotes.trim(),
      });
      setRecords((prev) =>
        prev.map((r) => (r.id === res.onboarding.id ? res.onboarding : r))
      );
      setSuggestions(res.next_candidates || []);
      setNotice(
        joining_status === "joined"
          ? `${selectedRecord.candidate_name} confirmed JOINED.`
          : `${selectedRecord.candidate_name} marked Not Joined; ${res.next_candidates.length} backup suggestion(s) loaded.`
      );
    } catch {
      setError("Joining status confirmation failed (requires HR Manager onboarding.approve).");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <BlurFade delay={0.03}>
        <Card className="border-primary-border bg-primary-pale/30">
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <CardTitle>Onboarding Verification &amp; Joining</CardTitle>
                <CardDescription>
                  7 mandatory document checks (encrypted references, audit-logged views, HR reason
                  on rejection) and Day-1 joining confirmation.
                </CardDescription>
              </div>
              {canVerifyDocs && (
                <Button
                  size="sm"
                  variant="outline"
                  disabled={busy}
                  onClick={() => void handleSendJoiningReminders()}
                >
                  Send Joining Reminders
                </Button>
              )}
            </div>
          </CardHeader>
        </Card>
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

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <Card className="min-w-0 lg:col-span-4">
          <CardHeader>
            <CardTitle>Accepted Candidates ({records.length})</CardTitle>
            <CardDescription>Candidates who accepted an approved offer via Passkey.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2">
            {loading ? (
              <p className="text-xs text-ink-muted">Loading onboarding queue...</p>
            ) : records.length === 0 ? (
              <p className="text-xs text-ink-muted">
                No accepted offers in onboarding yet.
              </p>
            ) : (
              records.map((rec) => {
                const verifiedCount = rec.documents.filter((d) => d.status === "verified").length;
                return (
                  <button
                    key={rec.id}
                    type="button"
                    onClick={() => {
                      setSelectedId(rec.id);
                      setSuggestions([]);
                    }}
                    className={`w-full rounded-lg border p-3 text-left text-xs transition ${
                      selectedRecord?.id === rec.id
                        ? "border-primary bg-primary-pale/50"
                        : "border-border bg-surface hover:bg-canvas"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-ink">{rec.candidate_name}</span>
                      <Badge variant={joiningStatusVariant(rec.joining_status)}>
                        {rec.joining_status}
                      </Badge>
                    </div>
                    <p className="mt-1 text-ink-secondary">
                      {rec.designation} · Join {rec.expected_joining_date}
                    </p>
                    <p className="mt-0.5 text-[11px] text-ink-muted">
                      Verified Docs: {verifiedCount}/{rec.documents.length} · Reminders:{" "}
                      {rec.reminder_count}
                    </p>
                  </button>
                );
              })
            )}
          </CardContent>
        </Card>

        <Card className="min-w-0 lg:col-span-8">
          <CardHeader>
            <CardTitle>
              {selectedRecord
                ? `${selectedRecord.candidate_name} — 7-Document Onboarding Checklist`
                : "Onboarding Checklist"}
            </CardTitle>
            <CardDescription>
              {selectedRecord
                ? `${selectedRecord.job_title} · Expected Joining: ${selectedRecord.expected_joining_date}`
                : "Select a candidate on the left to review documents and confirm joining."}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4 text-xs">
            {!selectedRecord ? (
              <p className="text-ink-muted">No onboarding record selected.</p>
            ) : (
              <>
                <div className="space-y-2.5">
                  {selectedRecord.documents.map((doc) => (
                    <div
                      key={doc.id}
                      className="rounded-lg border border-border bg-canvas p-3 space-y-2"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <p className="font-semibold text-ink">{doc.doc_type_label}</p>
                          <p className="text-[11px] text-ink-secondary">
                            {doc.has_file
                              ? `${doc.original_filename} (${Math.max(1, Math.round(doc.size_bytes / 1024))} KB)`
                              : "Awaiting candidate upload"}
                            {doc.masked_reference ? ` · Ref: ${doc.masked_reference}` : ""}
                            {doc.reupload_count > 0 ? ` · Re-uploads: ${doc.reupload_count}` : ""}
                          </p>
                          {doc.verification_reason && (
                            <p className="mt-0.5 text-[11px] text-ink-muted">
                              Note: {doc.verification_reason}
                            </p>
                          )}
                        </div>
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge variant={docStatusVariant(doc.status)}>{doc.status}</Badge>
                          {doc.has_file && (
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => void handleDownloadDoc(doc)}
                            >
                              Download
                            </Button>
                          )}
                        </div>
                      </div>

                      {canVerifyDocs && doc.has_file && (
                        <div className="flex flex-wrap items-center gap-2 border-t border-border pt-2">
                          <Input
                            aria-label={`Verification or rejection reason for ${doc.doc_type_label}`}
                            className="h-8 flex-1 min-w-[180px]"
                            placeholder="Verification note or mandatory rejection reason..."
                            value={reasonsByDoc[doc.id] || ""}
                            onChange={(e) =>
                              setReasonsByDoc((prev) => ({
                                ...prev,
                                [doc.id]: e.target.value,
                              }))
                            }
                          />
                          <Button
                            size="sm"
                            disabled={busy}
                            onClick={() => void handleReviewDoc(doc, "verified")}
                          >
                            Verify
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            className="border-red-300 text-danger hover:bg-red-50 hover:text-danger"
                            disabled={busy}
                            onClick={() => void handleReviewDoc(doc, "rejected")}
                          >
                            Reject
                          </Button>
                        </div>
                      )}
                    </div>
                  ))}
                </div>

                <div className="rounded-lg border border-primary-border bg-primary-pale/30 p-3 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="font-semibold text-primary-deep">
                      Final Joining Confirmation (HR Manager)
                    </p>
                    <Badge variant={joiningStatusVariant(selectedRecord.joining_status)}>
                      Current: {selectedRecord.joining_status}
                    </Badge>
                  </div>
                  {canConfirmJoining ? (
                    <>
                      <div>
                        <Label htmlFor="joining-notes">Joining Verification / Day-1 Notes</Label>
                        <Textarea
                          id="joining-notes"
                          rows={2}
                          value={joiningNotes}
                          onChange={(e) => setJoiningNotes(e.target.value)}
                          placeholder="Reported at Bengaluru office, badge issued..."
                        />
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <Button
                          size="sm"
                          disabled={busy}
                          onClick={() => void handleConfirmJoining("joined")}
                        >
                          Confirm Joined
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          className="border-red-300 text-danger hover:bg-red-50 hover:text-danger"
                          disabled={busy}
                          onClick={() => void handleConfirmJoining("not_joined")}
                        >
                          Mark Not Joined
                        </Button>
                      </div>
                    </>
                  ) : (
                    <p className="text-ink-secondary">
                      Only authorized <strong>HR Manager</strong> accounts (
                      <code>onboarding.approve</code>) can confirm final Joined / Not Joined status.
                    </p>
                  )}

                  {suggestions.length > 0 && (
                    <div className="space-y-1.5 border-t border-border pt-2">
                      <p className="font-semibold text-ink">
                        Recommended Replacement Candidates ({suggestions.length})
                      </p>
                      {suggestions.map((s) => (
                        <div
                          key={s.application_id}
                          className="rounded border border-border bg-surface px-3 py-2"
                        >
                          <span className="font-semibold text-ink">{s.candidate_name}</span> · Score{" "}
                          {s.score}% · <code>{s.status}</code>
                          <p className="text-[11px] text-ink-secondary">{s.reason}</p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
