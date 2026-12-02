import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  fetchCandidateAptitudeDetailApi,
  reportCandidateViolationApi,
  saveCandidateAptitudeAnswerApi,
  startCandidateAptitudeApi,
  submitCandidateAptitudeApi,
  type CandidateAttemptRecord,
  type ViolationTypeValue,
} from "@/lib/api";
import { cn } from "@/lib/utils";

function canvasSnapshotBlob(videoEl: HTMLVideoElement | null): Promise<Blob> {
  return new Promise((resolve) => {
    const canvas = document.createElement("canvas");
    canvas.width = 320;
    canvas.height = 180;
    const ctx = canvas.getContext("2d");
    if (ctx) {
      if (videoEl && videoEl.readyState >= 2) {
        ctx.drawImage(videoEl, 0, 0, 320, 180);
      } else {
        ctx.fillStyle = "#EFF6FF";
        ctx.fillRect(0, 0, 320, 180);
        ctx.fillStyle = "#1E40AF";
        ctx.font = "14px sans-serif";
        ctx.fillText("Proctoring Frame Snapshot", 48, 92);
      }
    }
    canvas.toBlob(
      (b) => {
        if (b) {
          resolve(b);
        } else {
          // Minimal valid PNG bytes fallback
          resolve(
            new Blob(
              [
                new Uint8Array([
                  0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0x00, 0x00, 0x00, 0x0d,
                  0x49, 0x48, 0x44, 0x52, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01,
                  0x08, 0x02, 0x00, 0x00, 0x00, 0x90, 0x77, 0x53, 0xde,
                ]),
              ],
              { type: "image/png" }
            )
          );
        }
      },
      "image/png"
    );
  });
}

export function CandidateAptitudePage() {
  const { attemptId = "" } = useParams();
  const [attempt, setAttempt] = useState<CandidateAttemptRecord | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [warningBanner, setWarningBanner] = useState<string | null>(null);

  // Readiness & consent checks (ALL required before starting!)
  const [cameraReady, setCameraReady] = useState(false);
  const [microphoneReady, setMicrophoneReady] = useState(false);
  const [screenShareReady, setScreenShareReady] = useState(false);
  const [idPhotoChecked, setIdPhotoChecked] = useState(false);
  const [idPhotoBlob, setIdPhotoBlob] = useState<Blob | null>(null);
  const [rulesAccepted, setRulesAccepted] = useState(false);
  const [consentAccepted, setConsentAccepted] = useState(false);
  const [starting, setStarting] = useState(false);

  // Active exam runner state
  const [currentIdx, setCurrentIdx] = useState(0);
  const [selectedAnswers, setSelectedAnswers] = useState<Record<string, number | null>>({});
  const [secondsLeft, setSecondsLeft] = useState<number>(0);
  const [submitting, setSubmitting] = useState(false);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const camStreamRef = useRef<MediaStream | null>(null);
  const screenStreamRef = useRef<MediaStream | null>(null);
  const questionEnterRef = useRef<number>(Date.now());
  const attemptRef = useRef<CandidateAttemptRecord | null>(null);
  attemptRef.current = attempt;

  const stopMediaStreams = useCallback(() => {
    camStreamRef.current?.getTracks().forEach((t) => t.stop());
    screenStreamRef.current?.getTracks().forEach((t) => t.stop());
    camStreamRef.current = null;
    screenStreamRef.current = null;
    if (document.fullscreenElement && document.exitFullscreen) {
      void document.exitFullscreen().catch(() => undefined);
    }
  }, []);

  const loadAttempt = useCallback(async () => {
    if (!attemptId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await fetchCandidateAptitudeDetailApi(attemptId);
      setAttempt(data);
      setSelectedAnswers(data.saved_answers || {});
      if (data.status === "in_progress" && data.deadline_at) {
        const diff = Math.max(
          0,
          Math.floor((new Date(data.deadline_at).getTime() - Date.now()) / 1000)
        );
        setSecondsLeft(diff);
      }
    } catch {
      setError("Unable to load aptitude attempt or access denied.");
    } finally {
      setLoading(false);
    }
  }, [attemptId]);

  useEffect(() => {
    void loadAttempt();
    return () => {
      stopMediaStreams();
    };
  }, [loadAttempt, stopMediaStreams]);

  const reportViolation = useCallback(
    async (violationType: ViolationTypeValue, details: string) => {
      const active = attemptRef.current;
      if (!active || active.status !== "in_progress") return;
      try {
        const snap = await canvasSnapshotBlob(videoRef.current);
        const fd = new FormData();
        fd.append("violation_type", violationType);
        fd.append("evidence_type", "screenshot");
        fd.append("details", details);
        fd.append("evidence_file", new File([snap], "violation.png", { type: "image/png" }));
        const res = await reportCandidateViolationApi(active.id, fd);
        setAttempt(res.attempt);
        if (res.warning_banner === "warning_1") {
          setWarningBanner("Strike 1 of 3 Warning: Violation logged and integrity score updated.");
        } else if (res.warning_banner === "final_warning_2") {
          setWarningBanner("Strike 2 of 3 FINAL WARNING: One more violation freezes/terminates test.");
        } else {
          setWarningBanner(
            "Strike 3 Reached: Test frozen/terminated and sent for recruiter review."
          );
          stopMediaStreams();
        }
      } catch {
        // Ignore transient network errors when recording event
      }
    },
    [stopMediaStreams]
  );

  // Attach live camera track into video element whenever available
  useEffect(() => {
    if (videoRef.current && camStreamRef.current) {
      videoRef.current.srcObject = camStreamRef.current;
    }
  }, [cameraReady, attempt?.status]);

  // Countdown timer when active
  useEffect(() => {
    if (attempt?.status !== "in_progress" || !attempt.deadline_at) return;
    const interval = window.setInterval(() => {
      const rem = Math.max(
        0,
        Math.floor((new Date(attempt.deadline_at || "").getTime() - Date.now()) / 1000)
      );
      setSecondsLeft(rem);
      if (rem === 0) {
        window.clearInterval(interval);
        void submitCandidateAptitudeApi(attempt.id).then((done) => {
          setAttempt(done);
          stopMediaStreams();
        });
      }
    }, 1000);
    return () => window.clearInterval(interval);
  }, [attempt?.status, attempt?.deadline_at, attempt?.id, stopMediaStreams]);

  // Browser proctoring listeners during active attempt (tab switch, fullscreen exit, copy/paste)
  useEffect(() => {
    if (attempt?.status !== "in_progress") return;
    const onVisibility = () => {
      if (document.hidden) {
        void reportViolation("tab_switch", "Browser tab switched or minimized");
      }
    };
    const onFullscreenChange = () => {
      if (screenShareReady && !document.fullscreenElement) {
        void reportViolation("fullscreen_exit", "Exited full-screen mode during active test");
      }
    };
    const onCopyPaste = (e: ClipboardEvent) => {
      e.preventDefault();
      void reportViolation("copy_paste", `Clipboard ${e.type} blocked during aptitude test`);
    };

    document.addEventListener("visibilitychange", onVisibility);
    document.addEventListener("fullscreenchange", onFullscreenChange);
    document.addEventListener("copy", onCopyPaste);
    document.addEventListener("paste", onCopyPaste);
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      document.removeEventListener("fullscreenchange", onFullscreenChange);
      document.removeEventListener("copy", onCopyPaste);
      document.removeEventListener("paste", onCopyPaste);
    };
  }, [attempt?.status, reportViolation, screenShareReady]);

  const handleCheckCameraMic = async () => {
    setError(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setError("Camera/Microphone WebRTC API unavailable in this browser.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: true });
      camStreamRef.current = stream;
      if (videoRef.current) videoRef.current.srcObject = stream;
      setCameraReady(stream.getVideoTracks().length > 0);
      setMicrophoneReady(stream.getAudioTracks().length > 0);
    } catch {
      setError("Camera and microphone permission is mandatory to unlock this aptitude test.");
    }
  };

  const handleCheckScreenShare = async () => {
    setError(null);
    try {
      if (navigator.mediaDevices?.getDisplayMedia) {
        const display = await navigator.mediaDevices.getDisplayMedia({ video: true });
        screenStreamRef.current = display;
        const track = display.getVideoTracks()[0];
        if (track) {
          track.addEventListener("ended", () => {
            void reportViolation("screen_share_stopped", "Screen share stream stopped");
          });
        }
        setScreenShareReady(true);
      } else {
        setError("Screen share API unavailable in this browser.");
      }
      if (document.documentElement.requestFullscreen) {
        await document.documentElement.requestFullscreen().catch(() => undefined);
      }
    } catch {
      setError("Full-screen share permission is mandatory before starting the test.");
    }
  };

  const handleCaptureIdPhoto = async () => {
    setError(null);
    if (!cameraReady) {
      setError("Verify Camera & Microphone first before capturing live ID photo.");
      return;
    }
    const snap = await canvasSnapshotBlob(videoRef.current);
    setIdPhotoBlob(snap);
    setIdPhotoChecked(true);
  };

  const handleStartTest = async () => {
    if (!attempt) return;
    setError(null);
    setStarting(true);
    try {
      const fd = new FormData();
      fd.append("camera_ready", String(cameraReady));
      fd.append("microphone_ready", String(microphoneReady));
      fd.append("screen_share_ready", String(screenShareReady));
      fd.append("id_photo_checked", String(idPhotoChecked));
      fd.append("rules_accepted", String(rulesAccepted));
      fd.append("recording_consent_accepted", String(consentAccepted));
      if (idPhotoBlob) {
        fd.append("id_photo_file", new File([idPhotoBlob], "id_photo.png", { type: "image/png" }));
      }
      const started = await startCandidateAptitudeApi(attempt.id, fd);
      setAttempt(started);
      if (started.deadline_at) {
        setSecondsLeft(
          Math.max(0, Math.floor((new Date(started.deadline_at).getTime() - Date.now()) / 1000))
        );
      }
      setSelectedAnswers(started.saved_answers || {});
      questionEnterRef.current = Date.now();
    } catch {
      setError(
        "Complete all 6 mandatory readiness checks (Camera, Mic, Screen Share, ID Photo, Rules, DPDP Consent)."
      );
    } finally {
      setStarting(false);
    }
  };

  const handleSelectOption = async (questionId: string, optionIdx: number) => {
    if (!attempt || attempt.status !== "in_progress") return;
    setSelectedAnswers((prev) => ({ ...prev, [questionId]: optionIdx }));
    const spent = Math.max(1, Math.round((Date.now() - questionEnterRef.current) / 1000));
    try {
      await saveCandidateAptitudeAnswerApi(attempt.id, {
        question_id: questionId,
        selected_option_index: optionIdx,
        time_spent_seconds: spent,
      });
    } catch {
      setError("Failed to save answer.");
    }
  };

  const handleSubmit = async () => {
    if (!attempt) return;
    setSubmitting(true);
    setError(null);
    try {
      const done = await submitCandidateAptitudeApi(attempt.id);
      setAttempt(done);
      stopMediaStreams();
    } catch {
      setError("Unable to submit aptitude test.");
    } finally {
      setSubmitting(false);
    }
  };

  const allReady =
    cameraReady &&
    microphoneReady &&
    screenShareReady &&
    idPhotoChecked &&
    rulesAccepted &&
    consentAccepted;

  const formatClock = (totalSecs: number) => {
    const mins = Math.floor(totalSecs / 60);
    const secs = totalSecs % 60;
    return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  };

  const currentQuestion = attempt?.question_paper?.[currentIdx] || null;

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="border-b border-border bg-surface">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div>
            <p className="text-sm font-semibold text-ink">
              {attempt?.test_title || "Proctored Aptitude Assessment"}
            </p>
            <p className="text-xs text-ink-muted">{attempt?.job_title || "Candidate Portal"}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {attempt?.status === "in_progress" && (
              <>
                <span className="inline-flex items-center gap-1.5 rounded-full border border-red-300 bg-red-50 px-2.5 py-1 text-xs font-semibold text-danger">
                  <span className="h-2 w-2 rounded-full bg-danger" />
                  REC · Proctoring Active
                </span>
                <Badge variant="primary">Time Left: {formatClock(secondsLeft)}</Badge>
                <Badge variant={attempt.violation_count > 0 ? "warning" : "success"}>
                  Integrity: {attempt.integrity_score}/100 ({attempt.violation_count}/3 strikes)
                </Badge>
              </>
            )}
            <Button variant="outline" size="sm" asChild>
              <Link to="/candidate">Candidate Home</Link>
            </Button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-5xl space-y-5 px-4 py-6 sm:px-6">
        {error && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-danger">
            {error}
          </div>
        )}
        {warningBanner && (
          <div role="status" className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs font-semibold text-amber-900">
            {warningBanner}
          </div>
        )}

        {loading ? (
          <p className="text-sm text-ink-muted">Loading aptitude room...</p>
        ) : !attempt ? (
          <p className="text-sm text-ink-muted">Attempt not found.</p>
        ) : attempt.status === "invited" ? (
          <Card>
            <CardHeader>
              <CardTitle>Mandatory Pre-Test Readiness &amp; Proctoring Consent</CardTitle>
              <CardDescription>{attempt.instructions}</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-5 md:grid-cols-2">
              <div className="space-y-3 text-xs">
                <div className="flex items-center justify-between rounded-lg border border-border bg-canvas p-3">
                  <div>
                    <p className="font-semibold text-ink">1. Camera &amp; Microphone</p>
                    <p className="text-ink-muted">Required live video + audio check</p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge variant={cameraReady && microphoneReady ? "success" : "warning"}>
                      {cameraReady && microphoneReady ? "Ready" : "Pending"}
                    </Badge>
                    <Button type="button" size="sm" onClick={() => void handleCheckCameraMic()}>
                      Verify Cam/Mic
                    </Button>
                  </div>
                </div>

                <div className="flex items-center justify-between rounded-lg border border-border bg-canvas p-3">
                  <div>
                    <p className="font-semibold text-ink">2. Screen Share &amp; Fullscreen</p>
                    <p className="text-ink-muted">Required entire-screen monitoring</p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge variant={screenShareReady ? "success" : "warning"}>
                      {screenShareReady ? "Ready" : "Pending"}
                    </Badge>
                    <Button type="button" size="sm" onClick={() => void handleCheckScreenShare()}>
                      Share Screen
                    </Button>
                  </div>
                </div>

                <div className="flex items-center justify-between rounded-lg border border-border bg-canvas p-3">
                  <div>
                    <p className="font-semibold text-ink">3. Live ID Photo Match</p>
                    <p className="text-ink-muted">Capture face snapshot before test unlock</p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge variant={idPhotoChecked ? "success" : "warning"}>
                      {idPhotoChecked ? "Verified" : "Pending"}
                    </Badge>
                    <Button type="button" size="sm" onClick={() => void handleCaptureIdPhoto()}>
                      Capture ID Photo
                    </Button>
                  </div>
                </div>

                <label className="flex items-start gap-2 rounded-lg border border-border bg-canvas p-3">
                  <input
                    type="checkbox"
                    checked={rulesAccepted}
                    onChange={(e) => setRulesAccepted(e.target.checked)}
                    className="mt-0.5 h-4 w-4 accent-primary"
                  />
                  <span>
                    I understand the 3-strike policy (tab switch, multiple faces, stopping screen
                    share, or copy/paste triggers warnings and freeze/review).
                  </span>
                </label>

                <label className="flex items-start gap-2 rounded-lg border border-primary-border bg-primary-pale/40 p-3">
                  <input
                    type="checkbox"
                    checked={consentAccepted}
                    onChange={(e) => setConsentAccepted(e.target.checked)}
                    className="mt-0.5 h-4 w-4 accent-primary"
                  />
                  <span>
                    I consent under India DPDP Act 2023 to webcam, audio, and screen-share recording
                    during this assessment (90-day retention).
                  </span>
                </label>

                <Button
                  type="button"
                  className="w-full"
                  disabled={!allReady || starting}
                  onClick={() => void handleStartTest()}
                >
                  {starting ? "Unlocking Test..." : "Start Proctored Test"}
                </Button>
              </div>

              <div className="space-y-3 rounded-lg border border-border bg-canvas p-4 text-xs">
                <p className="font-semibold text-ink">Live Camera Preview</p>
                <video
                  ref={videoRef}
                  autoPlay
                  muted
                  playsInline
                  className="h-52 w-full rounded-lg border border-border bg-slate-900 object-cover"
                />
                <p className="text-[11px] text-ink-muted">
                  Duration: {attempt.duration_minutes} minutes · Pass mark: above 50% + integrity
                  review cleared.
                </p>
              </div>
            </CardContent>
          </Card>
        ) : attempt.status === "in_progress" ? (
          <div className="grid gap-5 lg:grid-cols-12">
            <Card className="lg:col-span-8">
              <CardHeader>
                <div className="flex items-center justify-between gap-2">
                  <CardTitle className="text-base">
                    Question {currentIdx + 1} of {attempt.question_paper.length}
                  </CardTitle>
                  {currentQuestion && (
                    <Badge variant="primary">
                      {currentQuestion.topic} · {currentQuestion.difficulty} ({currentQuestion.marks}{" "}
                      mark)
                    </Badge>
                  )}
                </div>
              </CardHeader>
              <CardContent className="space-y-4">
                {currentQuestion && (
                  <>
                    <p className="text-sm font-medium text-ink">{currentQuestion.question_text}</p>
                    <div className="space-y-2">
                      {currentQuestion.options.map((opt, oIdx) => {
                        const chosen =
                          selectedAnswers[currentQuestion.question_id] === oIdx;
                        return (
                          <button
                            key={`${currentQuestion.question_id}-${oIdx}`}
                            type="button"
                            onClick={() =>
                              void handleSelectOption(currentQuestion.question_id, oIdx)
                            }
                            className={cn(
                              "flex w-full items-center gap-3 rounded-lg border px-3.5 py-2.5 text-left text-xs transition-colors",
                              chosen
                                ? "border-primary bg-primary-pale text-primary-deep font-semibold"
                                : "border-border bg-surface hover:border-primary-border"
                            )}
                          >
                            <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-current text-[11px]">
                              {String.fromCharCode(65 + oIdx)}
                            </span>
                            <span>{opt}</span>
                          </button>
                        );
                      })}
                    </div>
                  </>
                )}

                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={currentIdx === 0}
                    onClick={() => {
                      questionEnterRef.current = Date.now();
                      setCurrentIdx((i) => Math.max(0, i - 1));
                    }}
                  >
                    Previous
                  </Button>
                  <div className="flex gap-2">
                    {currentIdx < attempt.question_paper.length - 1 ? (
                      <Button
                        type="button"
                        size="sm"
                        onClick={() => {
                          questionEnterRef.current = Date.now();
                          setCurrentIdx((i) =>
                            Math.min(attempt.question_paper.length - 1, i + 1)
                          );
                        }}
                      >
                        Next Question
                      </Button>
                    ) : (
                      <Button
                        type="button"
                        size="sm"
                        disabled={submitting}
                        onClick={() => void handleSubmit()}
                      >
                        {submitting ? "Submitting..." : "Submit Test"}
                      </Button>
                    )}
                  </div>
                </div>
              </CardContent>
            </Card>

            <Card className="lg:col-span-4">
              <CardHeader>
                <CardTitle className="text-sm">Proctoring Monitor &amp; Palette</CardTitle>
              </CardHeader>
              <CardContent className="space-y-4 text-xs">
                <video
                  ref={videoRef}
                  autoPlay
                  muted
                  playsInline
                  className="h-32 w-full rounded border border-border bg-slate-900 object-cover"
                />
                <div className="flex flex-wrap gap-1.5">
                  {attempt.question_paper.map((q, idx) => (
                    <button
                      key={q.question_id}
                      type="button"
                      onClick={() => {
                        questionEnterRef.current = Date.now();
                        setCurrentIdx(idx);
                      }}
                      className={cn(
                        "h-8 w-8 rounded border text-xs font-semibold",
                        idx === currentIdx
                          ? "border-primary bg-primary text-white"
                          : selectedAnswers[q.question_id] !== undefined &&
                              selectedAnswers[q.question_id] !== null
                            ? "border-primary-border bg-primary-pale text-primary-deep"
                            : "border-border bg-surface text-ink-secondary"
                      )}
                    >
                      {idx + 1}
                    </button>
                  ))}
                </div>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="w-full"
                  disabled={submitting}
                  onClick={() => void handleSubmit()}
                >
                  Finish &amp; Submit Early
                </Button>
              </CardContent>
            </Card>
          </div>
        ) : (
          <Card>
            <CardHeader>
              <CardTitle>
                Assessment Status: {attempt.status.toUpperCase()}
              </CardTitle>
              <CardDescription>
                {attempt.status === "frozen" || attempt.status === "terminated"
                  ? "This session triggered the 3-strike policy and is pending recruiter integrity review."
                  : attempt.is_flagged
                    ? "Your answers are recorded; flagged proctoring items are under recruiter review."
                    : attempt.passed
                      ? "Congratulations! You scored above 50% with clean integrity and advance to Round 1."
                      : "Your score has been recorded."}
              </CardDescription>
            </CardHeader>
            <CardContent className="grid gap-3 text-xs sm:grid-cols-3">
              <div className="rounded border border-border bg-canvas p-3">
                <p className="text-ink-muted">Score</p>
                <p className="text-lg font-bold text-primary-deep">{attempt.score_percentage}%</p>
              </div>
              <div className="rounded border border-border bg-canvas p-3">
                <p className="text-ink-muted">Integrity Score</p>
                <p className="text-lg font-bold text-ink">{attempt.integrity_score}/100</p>
              </div>
              <div className="rounded border border-border bg-canvas p-3">
                <p className="text-ink-muted">Review Status</p>
                <p className="text-sm font-semibold text-ink">{attempt.integrity_review_status}</p>
              </div>
            </CardContent>
          </Card>
        )}
      </main>
    </div>
  );
}
