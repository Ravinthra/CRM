import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  bookCandidateSlotApi,
  completeCandidateInterviewApi,
  fetchCandidateInterviewDetailApi,
  fetchCandidateInterviewsApi,
  rescheduleCandidateInterviewApi,
  startCandidateInterviewApi,
  submitCandidateInterviewConsentApi,
  submitCandidateInterviewTurnApi,
  uploadCandidateInterviewRecordingApi,
  type InterviewCandidateRecord,
  type InterviewerAvailabilityRecord,
} from "@/lib/api";

export function CandidateInterviewPage() {
  const { interviewId } = useParams();

  const [interview, setInterview] = useState<InterviewCandidateRecord | null>(null);
  const [availableSlots, setAvailableSlots] = useState<InterviewerAvailabilityRecord[]>([]);
  const [selectedSlotId, setSelectedSlotId] = useState("");
  const [rescheduleReason, setRescheduleReason] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Live room state (zero distracting motion per AGENTS.md 14.3)
  const [answerText, setAnswerText] = useState("");
  const [usedVoice, setUsedVoice] = useState(false);
  const [submittingTurn, setSubmittingTurn] = useState(false);
  const [completing, setCompleting] = useState(false);
  const [cameraActive, setCameraActive] = useState(false);
  const [latestFollowupNotice, setLatestFollowupNotice] = useState<string | null>(null);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const recordedChunksRef = useRef<BlobPart[]>([]);
  const questionEnterRef = useRef<number>(Date.now());

  const stopMedia = useCallback(() => {
    try {
      if (recorderRef.current && recorderRef.current.state !== "inactive") {
        recorderRef.current.stop();
      }
    } catch {
      // Ignore recorder stop race
    }
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    setCameraActive(false);
  }, []);

  const loadData = useCallback(
    async (silent = false) => {
      if (!interviewId) return;
      if (!silent) setLoading(true);
      setError(null);
      try {
        const [detail, listResp] = await Promise.all([
          fetchCandidateInterviewDetailApi(interviewId),
          fetchCandidateInterviewsApi(),
        ]);
        setInterview(detail);
        setAvailableSlots(listResp.available_slots);
        setSelectedSlotId((prev) => prev || listResp.available_slots[0]?.id || "");
      } catch {
        setError("Interview invitation not found.");
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [interviewId]
  );

  useEffect(() => {
    void loadData(false);
  }, [loadData]);

  useEffect(() => {
    return () => stopMedia();
  }, [stopMedia]);

  useEffect(() => {
    if (videoRef.current && streamRef.current && videoRef.current.srcObject !== streamRef.current) {
      videoRef.current.srcObject = streamRef.current;
    }
  });

  const startLocalPreviewAndRecorder = async (consentActive: boolean) => {
    if (!navigator.mediaDevices?.getUserMedia) return;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: true });
      streamRef.current = stream;
      setCameraActive(true);
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
      }
      if (consentActive && typeof MediaRecorder !== "undefined") {
        try {
          const rec = new MediaRecorder(stream);
          recordedChunksRef.current = [];
          rec.ondataavailable = (ev) => {
            if (ev.data && ev.data.size > 0) recordedChunksRef.current.push(ev.data);
          };
          rec.start(1000);
          recorderRef.current = rec;
        } catch {
          // Synthetic canvas MediaStreams may omit codecs in some environments
        }
      }
    } catch {
      setError("Camera/microphone permission is needed for voice/video recording.");
    }
  };

  const handleBookSlot = async () => {
    if (!interview || !selectedSlotId) return;
    setError(null);
    setNotice(null);
    try {
      const updated = await bookCandidateSlotApi(interview.id, selectedSlotId);
      setInterview(updated);
      setNotice("Round 1 slot booked cleanly and calendar invitation dispatched.");
      await loadData(true);
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Unable to book selected slot.";
      setError(msg);
    }
  };

  const handleReschedule = async () => {
    if (!interview || !selectedSlotId) return;
    setError(null);
    setNotice(null);
    try {
      const updated = await rescheduleCandidateInterviewApi(
        interview.id,
        selectedSlotId,
        rescheduleReason
      );
      setInterview(updated);
      setRescheduleReason("");
      setNotice("Interview rescheduled (1 of 1 reschedule allowance used).");
      await loadData(true);
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Reschedule request rejected.";
      setError(msg);
    }
  };

  const handleConsent = async (accepted: boolean) => {
    if (!interview) return;
    setError(null);
    setNotice(null);
    try {
      const updated = await submitCandidateInterviewConsentApi(interview.id, accepted);
      setInterview(updated);
      if (!accepted) {
        stopMedia();
        setNotice("Recording consent withdrawn; capture stopped cleanly.");
      } else {
        setNotice("DPDP recording consent recorded ('I agree'). You may start the interview room.");
      }
    } catch {
      setError("Failed to record DPDP consent decision.");
    }
  };

  const handleStartRoom = async () => {
    if (!interview) return;
    setError(null);
    setNotice(null);
    try {
      const res = await startCandidateInterviewApi(interview.id);
      setInterview(res.interview);
      questionEnterRef.current = Date.now();
      await startLocalPreviewAndRecorder(res.interview.recording_consent_accepted);
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        'Please click "I agree" to consent before entering the interview.';
      setError(msg);
    }
  };

  const handleSpeakQuestion = (text: string) => {
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
        window.speechSynthesis.speak(new SpeechSynthesisUtterance(text));
      } catch {
        // Ignore headless speechSynthesis errors
      }
    }
  };

  const handleSubmitTurn = async () => {
    if (!interview || !answerText.trim()) {
      setError("Please enter or dictate an answer before submitting.");
      return;
    }
    setSubmittingTurn(true);
    setError(null);
    setLatestFollowupNotice(null);
    try {
      const qIdx = interview.current_question_index;
      const elapsed = Math.max(1, Math.round((Date.now() - questionEnterRef.current) / 1000));
      const res = await submitCandidateInterviewTurnApi(interview.id, {
        question_index: qIdx,
        answer_text: answerText.trim(),
        duration_seconds: elapsed,
        used_voice: usedVoice,
      });
      if (res.followup_generated) {
        setLatestFollowupNotice("AI added an adaptive follow-up question to clarify detail.");
      }
      const refreshed = await fetchCandidateInterviewDetailApi(interview.id);
      setInterview(refreshed);
      setAnswerText("");
      setUsedVoice(false);
      questionEnterRef.current = Date.now();
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Failed to submit interview response.";
      setError(msg);
    } finally {
      setSubmittingTurn(false);
    }
  };

  const handleCompleteInterview = async () => {
    if (!interview) return;
    setCompleting(true);
    setError(null);
    try {
      const consentActive =
        interview.recording_consent_accepted && !interview.recording_withdrawn_at;
      if (consentActive && recordedChunksRef.current.length > 0) {
        const blob = new Blob(recordedChunksRef.current, { type: "video/webm" });
        const fd = new FormData();
        fd.append("recording", new File([blob], "round1.webm", { type: "video/webm" }));
        fd.append("duration_seconds", "30");
        try {
          await uploadCandidateInterviewRecordingApi(interview.id, fd);
        } catch {
          // Do not block completion if synthetic stream produced empty webm bytes
        }
      }
      stopMedia();
      const res = await completeCandidateInterviewApi(interview.id);
      setInterview(res.interview);
      setNotice(
        `Round 1 completed! Weighted score: ${res.scorecard.weighted_total_score}% (${
          res.scorecard.passed ? "PASSED" : "Completed"
        }).`
      );
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Answer at least one question before finalizing Round 1.";
      setError(msg);
    } finally {
      setCompleting(false);
    }
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-canvas p-6 text-sm text-ink-secondary">
        Loading Round 1 Interview Room...
      </div>
    );
  }

  if (!interview) {
    return (
      <div className="min-h-screen bg-canvas p-6">
        <Card className="mx-auto max-w-lg">
          <CardContent className="space-y-3 p-6">
            <p className="text-sm text-danger">{error || "Interview unavailable."}</p>
            <Button size="sm" asChild>
              <Link to="/candidate">Back to Candidate Portal</Link>
            </Button>
          </CardContent>
        </Card>
      </div>
    );
  }

  const currentQuestion = interview.questions[interview.current_question_index] || null;
  const allQuestionsAnswered =
    interview.questions.length > 0 &&
    interview.current_question_index >= interview.questions.length;

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="border-b border-border bg-surface">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div>
            <p className="text-sm font-bold text-ink">{interview.title}</p>
            <p className="text-xs text-ink-muted">
              {interview.job_title} · {interview.question_count} Questions ·{" "}
              {interview.duration_minutes} Minutes
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {interview.status === "in_progress" &&
              interview.recording_consent_accepted &&
              !interview.recording_withdrawn_at && (
                <Badge variant="danger">● REC · Recording Active</Badge>
              )}
            {interview.recording_withdrawn_at && (
              <Badge variant="warning">Recording Paused · Consent Withdrawn</Badge>
            )}
            <Badge variant="primary">{interview.status}</Badge>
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
          <div className="rounded-lg border border-blue-200 bg-primary-pale p-3 text-xs text-primary">
            {notice}
          </div>
        )}

        {(interview.can_book ||
          interview.can_reschedule ||
          interview.status === "scheduled" ||
          interview.status === "rescheduled") && (
          <Card>
            <CardHeader>
              <CardTitle className="text-base">
                {interview.can_book
                  ? "Select Your Round 1 Interview Slot"
                  : interview.can_reschedule
                    ? "Scheduled Slot & Reschedule Option (Max 1 Reschedule)"
                    : "Confirmed Round 1 Interview Slot"}
              </CardTitle>
              <CardDescription>
                {interview.scheduled_start_at
                  ? `Confirmed: ${new Date(interview.scheduled_start_at).toLocaleString()} (${
                      interview.calendar_provider
                    })`
                  : "Pick an available slot to trigger calendar sync & confirmation."}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              {(interview.can_book || interview.can_reschedule) &&
                (availableSlots.length === 0 ? (
                  <p className="text-xs text-ink-muted">
                    No open slots available right now; contact your recruiter.
                  </p>
                ) : (
                  <div className="grid gap-3 md:grid-cols-3">
                    <div className="space-y-1 md:col-span-2">
                      <Label htmlFor="cand-slot-select">Available Slots</Label>
                      <select
                        id="cand-slot-select"
                        className="w-full rounded-md border border-border bg-surface px-3 py-2 text-xs text-ink"
                        value={selectedSlotId}
                        onChange={(e) => setSelectedSlotId(e.target.value)}
                      >
                        {availableSlots.map((s) => (
                          <option key={s.id} value={s.id}>
                            {new Date(s.start_at).toLocaleString()} · {s.interviewer_name} (
                            {s.calendar_provider})
                          </option>
                        ))}
                      </select>
                    </div>
                    {interview.can_reschedule && (
                      <div className="space-y-1">
                        <Label htmlFor="cand-resched-reason">Reschedule Reason (Optional)</Label>
                        <Input
                          id="cand-resched-reason"
                          value={rescheduleReason}
                          onChange={(e) => setRescheduleReason(e.target.value)}
                          placeholder="Schedule conflict"
                        />
                      </div>
                    )}
                  </div>
                ))}

              <div className="flex flex-wrap gap-2">
                {interview.can_book && (
                  <Button
                    size="sm"
                    disabled={!selectedSlotId}
                    onClick={() => void handleBookSlot()}
                  >
                    Book Selected Slot
                  </Button>
                )}
                {interview.can_reschedule && (
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={!selectedSlotId}
                    onClick={() => void handleReschedule()}
                  >
                    Reschedule Once ({1 - interview.reschedule_count} remaining)
                  </Button>
                )}
                {!interview.can_book && interview.reschedule_count >= 1 && (
                  <Badge variant="neutral">Reschedule limit reached (1/1 used)</Badge>
                )}
              </div>
            </CardContent>
          </Card>
        )}

        {(interview.status === "scheduled" || interview.status === "rescheduled") && (
          <Card>
            <CardHeader>
              <CardTitle className="text-base">
                Pre-Interview Explicit Recording Consent (DPDP Act 2023)
              </CardTitle>
              <CardDescription>
                Recording and live speech transcription start only after you explicitly click
                &ldquo;I agree&rdquo;.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="rounded-lg border border-blue-200 bg-primary-pale p-3 text-xs text-ink">
                Your Round 1 responses cover {interview.question_count} questions tailored to{" "}
                <strong>{interview.job_title}</strong> and your CV profile, with adaptive follow-up
                questions on brief answers.
              </div>
              <div className="flex flex-wrap gap-3">
                <Button
                  variant={interview.recording_consent_accepted ? "outline" : "default"}
                  onClick={() => void handleConsent(true)}
                >
                  I agree &mdash; Consent to Recording &amp; Transcript
                </Button>
                <Button
                  disabled={!interview.recording_consent_accepted}
                  onClick={() => void handleStartRoom()}
                >
                  Start AI Round 1 Interview
                </Button>
              </div>
            </CardContent>
          </Card>
        )}

        {interview.status === "in_progress" && (
          <div className="grid gap-6 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <CardTitle className="text-base">
                    {currentQuestion
                      ? `Question ${currentQuestion.index + 1} of ${interview.questions.length}`
                      : "All Questions Answered"}
                  </CardTitle>
                  <div className="flex flex-wrap gap-2">
                    {currentQuestion && (
                      <Badge variant="primary">{currentQuestion.dimension}</Badge>
                    )}
                    {currentQuestion?.is_followup && (
                      <Badge variant="warning">Adaptive Follow-up</Badge>
                    )}
                  </div>
                </div>
              </CardHeader>
              <CardContent className="space-y-4">
                {latestFollowupNotice && (
                  <div className="rounded-lg border border-blue-200 bg-primary-pale p-2.5 text-xs text-primary">
                    {latestFollowupNotice}
                  </div>
                )}

                {currentQuestion && !allQuestionsAnswered ? (
                  <>
                    <div className="rounded-lg border border-border bg-canvas p-4">
                      <p className="text-sm font-semibold text-ink">
                        {currentQuestion.question_text}
                      </p>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        className="mt-3"
                        onClick={() => handleSpeakQuestion(currentQuestion.question_text)}
                      >
                        <i className="bi bi-volume-up" aria-hidden="true" /> Read Question Aloud
                      </Button>
                    </div>

                    <div className="space-y-2">
                      <Label htmlFor="cand-answer">
                        Your Spoken / Written Answer (Live Captioned)
                      </Label>
                      <Textarea
                        id="cand-answer"
                        rows={4}
                        value={answerText}
                        onChange={(e) => setAnswerText(e.target.value)}
                        placeholder="Provide a structured technical explanation with concrete examples and trade-offs..."
                      />
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <label className="flex items-center gap-2 text-xs text-ink-secondary">
                        <input
                          type="checkbox"
                          checked={usedVoice}
                          onChange={(e) => setUsedVoice(e.target.checked)}
                        />
                        Mark response as voice-captured via Azure Speech STT
                      </label>
                      <Button
                        disabled={submittingTurn}
                        onClick={() => void handleSubmitTurn()}
                      >
                        {submittingTurn ? "Saving Answer..." : "Submit Answer"}
                      </Button>
                    </div>
                  </>
                ) : (
                  <div className="space-y-3 rounded-lg border border-blue-200 bg-primary-pale p-4 text-xs">
                    <p className="font-semibold text-ink">
                      You have completed all {interview.questions.length} Round 1 questions.
                    </p>
                    <p className="text-ink-secondary">
                      Click below to save your consented recording &amp; compute the 35/25/20/10/10
                      scorecard.
                    </p>
                  </div>
                )}

                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-4">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => void handleConsent(false)}
                  >
                    Withdraw Recording Consent
                  </Button>
                  <Button
                    disabled={completing || (interview.transcript?.turns_json.length || 0) === 0}
                    onClick={() => void handleCompleteInterview()}
                  >
                    {completing ? "Scoring..." : "Finish & Generate Scorecard"}
                  </Button>
                </div>
              </CardContent>
            </Card>

            <div className="space-y-4">
              <Card>
                <CardHeader>
                  <CardTitle className="text-sm">Voice/Video &amp; Consent Monitor</CardTitle>
                </CardHeader>
                <CardContent className="space-y-2">
                  <div className="overflow-hidden rounded-lg border border-border bg-slate-900">
                    <video
                      ref={videoRef}
                      autoPlay
                      muted
                      playsInline
                      className="h-36 w-full object-cover"
                    />
                  </div>
                  <p className="text-[11px] text-ink-muted">
                    Stream: {cameraActive ? "Active" : "Standby"} · Consent:{" "}
                    {interview.recording_consent_accepted ? "Accepted" : "Withdrawn"}
                  </p>
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle className="text-sm">Live Captions &amp; Transcript</CardTitle>
                </CardHeader>
                <CardContent className="max-h-64 space-y-2 overflow-y-auto">
                  {(interview.transcript?.turns_json || []).length === 0 ? (
                    <p className="text-xs text-ink-muted">
                      Submitted turns appear here in real time.
                    </p>
                  ) : (
                    interview.transcript?.turns_json.map((t, i) => (
                      <div key={i} className="rounded border border-border bg-canvas p-2 text-[11px]">
                        <p className="font-semibold text-primary">Q{t.question_index + 1}</p>
                        <p className="text-ink-secondary">{t.answer_text}</p>
                      </div>
                    ))
                  )}
                </CardContent>
              </Card>
            </div>
          </div>
        )}

        {interview.status === "completed" && interview.scorecard && (
          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <CardTitle className="text-base">Round 1 AI Interview Scorecard</CardTitle>
                <Badge variant={interview.scorecard.passed ? "success" : "danger"}>
                  {interview.scorecard.weighted_total_score}% ·{" "}
                  {interview.scorecard.passed ? "PASSED (>= 60%)" : "Below Pass Mark"}
                </Badge>
              </div>
              <CardDescription>{interview.scorecard.summary_reason}</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-3 sm:grid-cols-5">
              <div className="rounded-lg border border-border bg-canvas p-3 text-xs">
                <p className="text-ink-muted">Technical (35%)</p>
                <p className="mt-1 text-lg font-bold text-primary">
                  {interview.scorecard.technical_score}%
                </p>
              </div>
              <div className="rounded-lg border border-border bg-canvas p-3 text-xs">
                <p className="text-ink-muted">Problem Solving (25%)</p>
                <p className="mt-1 text-lg font-bold text-primary">
                  {interview.scorecard.problem_solving_score}%
                </p>
              </div>
              <div className="rounded-lg border border-border bg-canvas p-3 text-xs">
                <p className="text-ink-muted">Practical (20%)</p>
                <p className="mt-1 text-lg font-bold text-primary">
                  {interview.scorecard.practical_score}%
                </p>
              </div>
              <div className="rounded-lg border border-border bg-canvas p-3 text-xs">
                <p className="text-ink-muted">Communication (10%)</p>
                <p className="mt-1 text-lg font-bold text-primary">
                  {interview.scorecard.communication_score}%
                </p>
              </div>
              <div className="rounded-lg border border-border bg-canvas p-3 text-xs">
                <p className="text-ink-muted">Confidence (10%)</p>
                <p className="mt-1 text-lg font-bold text-primary">
                  {interview.scorecard.confidence_score}%
                </p>
              </div>
            </CardContent>
          </Card>
        )}
      </main>
    </div>
  );
}
