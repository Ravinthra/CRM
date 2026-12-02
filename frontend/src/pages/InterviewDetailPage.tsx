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
  downloadInterviewRecordingBlobApi,
  fetchInterviewDetailApi,
  markInterviewNoShowApi,
  updateInterviewStaffApi,
  type InterviewStaffRecord,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

export function InterviewDetailPage() {
  const { interviewId } = useParams();
  const { hasPermission } = useAuth();
  const canUpdate = hasPermission("interviews.update");

  const [interview, setInterview] = useState<InterviewStaffRecord | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [humanNotes, setHumanNotes] = useState("");
  const [savingNotes, setSavingNotes] = useState(false);
  const loadEpochRef = useRef(0);
  const notesDirtyRef = useRef(false);

  const [mediaUrl, setMediaUrl] = useState<string | null>(null);
  const [mediaType, setMediaType] = useState<string>("video/webm");
  const [loadingMedia, setLoadingMedia] = useState(false);

  const loadDetail = useCallback(async () => {
    if (!interviewId) return;
    const epoch = ++loadEpochRef.current;
    setLoading(true);
    setError(null);
    try {
      const data = await fetchInterviewDetailApi(interviewId);
      if (epoch !== loadEpochRef.current) return;
      setInterview(data);
      if (!notesDirtyRef.current) {
        setHumanNotes(data.scorecard?.human_notes || "");
      }
    } catch {
      if (epoch !== loadEpochRef.current) return;
      setError("Interview record not found or outside your assigned scope.");
    } finally {
      if (epoch === loadEpochRef.current) {
        setLoading(false);
      }
    }
  }, [interviewId]);

  useEffect(() => {
    void loadDetail();
  }, [loadDetail]);

  useEffect(() => {
    return () => {
      if (mediaUrl) URL.revokeObjectURL(mediaUrl);
    };
  }, [mediaUrl]);

  const handleLoadRecording = async (recordingId?: string) => {
    if (!interview) return;
    setLoadingMedia(true);
    setError(null);
    try {
      const blob = await downloadInterviewRecordingBlobApi(interview.id, recordingId);
      if (mediaUrl) URL.revokeObjectURL(mediaUrl);
      const url = URL.createObjectURL(blob);
      setMediaUrl(url);
      setMediaType(blob.type || "video/webm");
    } catch {
      setError("Unable to stream authorized private interview recording.");
    } finally {
      setLoadingMedia(false);
    }
  };

  const handleSaveNotes = async (e: FormEvent) => {
    e.preventDefault();
    if (!interview || !humanNotes.trim()) {
      setError("Please enter review feedback notes before saving.");
      return;
    }
    setSavingNotes(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await updateInterviewStaffApi(interview.id, {
        human_notes: humanNotes.trim(),
      });
      setInterview(updated);
      notesDirtyRef.current = false;
      setNotice("Interviewer feedback saved and audited.");
    } catch {
      setError("Unable to save feedback notes (completed scorecard required).");
    } finally {
      setSavingNotes(false);
    }
  };

  const handleMarkNoShow = async () => {
    if (!interview) return;
    setError(null);
    setNotice(null);
    try {
      const updated = await markInterviewNoShowApi(interview.id, "Marked No-show from detail view");
      setInterview(updated);
      setNotice(`No-show updated -> ${updated.status}`);
    } catch {
      setError("Failed to trigger No-show action.");
    }
  };

  if (loading) {
    return (
      <Card>
        <CardContent className="p-6 text-sm text-ink-secondary">
          Loading Round 1 interview report...
        </CardContent>
      </Card>
    );
  }

  if (!interview) {
    return (
      <Card>
        <CardContent className="space-y-3 p-6">
          <p className="text-sm text-danger">{error || "Interview unavailable."}</p>
          <Button variant="outline" size="sm" asChild>
            <Link to="/app/interviews">Back to Interviews</Link>
          </Button>
        </CardContent>
      </Card>
    );
  }

  const sc = interview.scorecard;
  const chartData = sc
    ? [
        { name: "Tech 35%", score: sc.technical_score },
        { name: "Solve 25%", score: sc.problem_solving_score },
        { name: "Pract 20%", score: sc.practical_score },
        { name: "Comm 10%", score: sc.communication_score },
        { name: "Conf 10%", score: sc.confidence_score },
      ]
    : [];

  return (
    <BlurFade>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <Button variant="outline" size="sm" asChild className="mb-2">
              <Link to="/app/interviews">
                <i className="bi bi-arrow-left" aria-hidden="true" /> Back to Queue
              </Link>
            </Button>
            <h1 className="text-2xl font-bold text-ink">{interview.title}</h1>
            <p className="text-sm text-ink-secondary">
              {interview.candidate_name} ({interview.candidate_email}) · {interview.job_title}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant={sc?.passed ? "success" : "primary"}>{interview.status}</Badge>
            <Badge variant={interview.recording_consent_accepted ? "success" : "warning"}>
              {interview.recording_consent_accepted ? "Recording Consented" : "No Active Consent"}
            </Badge>
            {canUpdate &&
              (interview.status === "scheduled" || interview.status === "rescheduled") && (
                <Button variant="outline" size="sm" onClick={() => void handleMarkNoShow()}>
                  Mark No-show
                </Button>
              )}
          </div>
        </div>

        {error && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-danger">
            {error}
          </div>
        )}
        {notice && (
          <div className="rounded-lg border border-blue-200 bg-primary-pale p-3 text-xs text-primary">
            {notice}
          </div>
        )}

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Card>
            <CardContent className="p-4">
              <p className="text-xs font-medium text-ink-muted">Weighted Total (Pass &ge; 60%)</p>
              <p className="mt-1 text-2xl font-bold text-primary">
                {sc ? `${sc.weighted_total_score}%` : "Pending"}
              </p>
              <p className="text-xs text-ink-secondary">
                {sc ? (sc.passed ? "PASSED Round 1" : "Below 60% Threshold") : "Awaiting completion"}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-4">
              <p className="text-xs font-medium text-ink-muted">Schedule &amp; Sync</p>
              <p className="mt-1 text-sm font-semibold text-ink">
                {interview.scheduled_start_at
                  ? new Date(interview.scheduled_start_at).toLocaleString()
                  : "Pending Candidate Slot"}
              </p>
              <p className="text-xs text-ink-secondary">
                {interview.calendar_provider} ({interview.calendar_sync_mode})
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-4">
              <p className="text-xs font-medium text-ink-muted">Assigned Interviewer</p>
              <p className="mt-1 text-sm font-semibold text-ink">{interview.interviewer_name}</p>
              <p className="text-xs text-ink-secondary">
                Reschedules: {interview.reschedule_count}/1 · No-shows: {interview.no_show_count}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-4">
              <p className="text-xs font-medium text-ink-muted">Meeting &amp; Paper</p>
              <p className="mt-1 text-sm font-semibold text-ink">
                {interview.question_count} Qs · {interview.duration_minutes} min
              </p>
              <p className="truncate text-xs text-primary">{interview.meeting_link || "CRM Room"}</p>
            </CardContent>
          </Card>
        </div>

        {sc && (
          <Card>
            <CardHeader>
              <CardTitle className="text-base">
                Round 1 AI Scorecard (35% / 25% / 20% / 10% / 10%)
              </CardTitle>
              <CardDescription>
                {sc.summary_reason} · Model: <code>{sc.model_version}</code>
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-6">
              <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-5">
                {[
                  ["Technical (35%)", sc.technical_score],
                  ["Problem Solving (25%)", sc.problem_solving_score],
                  ["Practical (20%)", sc.practical_score],
                  ["Communication (10%)", sc.communication_score],
                  ["Confidence (10%)", sc.confidence_score],
                ].map(([label, val]) => (
                  <div
                    key={String(label)}
                    className="rounded-lg border border-border bg-canvas p-2.5 text-xs"
                  >
                    <p className="text-ink-muted">{label}</p>
                    <p className="mt-1 text-base font-bold text-primary">{val}%</p>
                  </div>
                ))}
              </div>

              <div className="h-60 w-full">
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

              <div className="grid gap-4 md:grid-cols-2">
                <div className="rounded-lg border border-border bg-canvas p-4">
                  <h3 className="text-xs font-bold uppercase text-ink-secondary">Strengths</h3>
                  <ul className="mt-2 list-disc space-y-1 pl-4 text-xs text-ink">
                    {sc.strengths_json.map((s, idx) => (
                      <li key={idx}>{s}</li>
                    ))}
                  </ul>
                </div>
                <div className="rounded-lg border border-border bg-canvas p-4">
                  <h3 className="text-xs font-bold uppercase text-ink-secondary">Areas to Probe</h3>
                  {sc.weak_areas_json.length === 0 ? (
                    <p className="mt-2 text-xs text-ink-muted">No major gaps flagged.</p>
                  ) : (
                    <ul className="mt-2 list-disc space-y-1 pl-4 text-xs text-ink">
                      {sc.weak_areas_json.map((w, idx) => (
                        <li key={idx}>{w}</li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>

              {canUpdate && (
                <form className="space-y-3 border-t border-border pt-4" onSubmit={(e) => void handleSaveNotes(e)}>
                  <Label htmlFor="human-notes">Interviewer / HR Review Notes</Label>
                  <Textarea
                    id="human-notes"
                    rows={3}
                    value={humanNotes}
                    onChange={(e) => {
                      notesDirtyRef.current = true;
                      setHumanNotes(e.target.value);
                    }}
                    placeholder="Record additional interviewer observations..."
                  />
                  <Button size="sm" type="submit" disabled={savingNotes}>
                    {savingNotes ? "Saving Feedback..." : "Save Reviewer Feedback"}
                  </Button>
                </form>
              )}
            </CardContent>
          </Card>
        )}

        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Private Recording Player</CardTitle>
              <CardDescription>
                Served via short-lived signed links (recordings.read &amp; audit logged).
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              {!interview.can_view_recordings ? (
                <p className="text-xs text-ink-muted">
                  Recordings and transcripts are restricted for your role per Brief Section 4A.
                </p>
              ) : interview.recordings.length === 0 ? (
                <p className="text-xs text-ink-muted">No consented recording uploaded yet.</p>
              ) : (
                <>
                  <div className="space-y-2">
                    {interview.recordings.map((rec, idx) => (
                      <div
                        key={rec.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-canvas p-3 text-xs"
                      >
                        <div>
                          <p className="font-semibold text-ink">
                            Recording Segment #{idx + 1} ({rec.content_type})
                          </p>
                          <p className="text-ink-muted">
                            {rec.size_bytes} bytes · Storage: {rec.storage_mode}
                          </p>
                        </div>
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={loadingMedia}
                          onClick={() => void handleLoadRecording(rec.id)}
                        >
                          <i className="bi bi-play-circle" aria-hidden="true" /> Stream Recording
                        </Button>
                      </div>
                    ))}
                  </div>
                  {mediaUrl && (
                    <div className="rounded-lg border border-border bg-slate-900 p-2">
                      {mediaType.startsWith("audio/") ? (
                        <audio controls className="w-full" src={mediaUrl} />
                      ) : (
                        <video controls className="max-h-64 w-full rounded" src={mediaUrl} />
                      )}
                    </div>
                  )}
                </>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Interview Q&amp;A Transcript</CardTitle>
              <CardDescription>
                Speech adapter:{" "}
                <code>{interview.transcript?.speech_adapter_mode || "not recorded"}</code>
              </CardDescription>
            </CardHeader>
            <CardContent className="max-h-96 space-y-3 overflow-y-auto">
              {!interview.can_view_recordings ? (
                <p className="text-xs text-ink-muted">
                  Transcript access restricted for Management role.
                </p>
              ) : !interview.transcript || interview.transcript.turns_json.length === 0 ? (
                <p className="text-xs text-ink-muted">No transcript turns recorded yet.</p>
              ) : (
                interview.transcript.turns_json.map((turn, idx) => (
                  <div key={idx} className="rounded-lg border border-border bg-canvas p-3 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-bold text-primary">
                        Q{turn.question_index + 1} · {turn.dimension}
                      </span>
                      {turn.is_followup && <Badge variant="primary">Follow-up</Badge>}
                    </div>
                    <p className="mt-1 font-medium text-ink">{turn.question_text}</p>
                    <p className="mt-2 rounded bg-surface p-2 text-ink-secondary">
                      {turn.answer_text}
                    </p>
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </BlurFade>
  );
}
