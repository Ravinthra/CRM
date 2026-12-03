import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { ChatbotWidget } from "@/components/ChatbotWidget";
import { SecurityEnrollmentCard } from "@/components/SecurityEnrollmentCard";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import {
  downloadCandidateDpdpExportApi,
  fetchCandidateAptitudeAttemptsApi,
  fetchCandidateAssessmentsApi,
  fetchCandidateInterviewsApi,
  fetchCandidateOffersApi,
  fetchCandidateOnboardingApi,
  fetchCandidatePortalApplicationsApi,
  fetchCandidatePortalSummaryApi,
  requestCandidateDpdpDeletionApi,
  submitCandidateConsentApi,
  type ApplicationRecord,
  type AssessmentAttemptCandidateRecord,
  type CandidateAttemptRecord,
  type InterviewCandidateRecord,
  type OfferLetterCandidateRecord,
  type OnboardingRecordItem,
  type PortalSummaryResponse,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { triggerBlobDownload } from "@/lib/utils";

export function CandidatePortalPage() {
  const { logout } = useAuth();
  const navigate = useNavigate();
  const [summary, setSummary] = useState<PortalSummaryResponse | null>(null);
  const [applications, setApplications] = useState<ApplicationRecord[]>([]);
  const [attempts, setAttempts] = useState<CandidateAttemptRecord[]>([]);
  const [interviews, setInterviews] = useState<InterviewCandidateRecord[]>([]);
  const [round2Assessments, setRound2Assessments] = useState<AssessmentAttemptCandidateRecord[]>([]);
  const [offers, setOffers] = useState<OfferLetterCandidateRecord[]>([]);
  const [onboardingList, setOnboardingList] = useState<OnboardingRecordItem[]>([]);
  const [dpdpBusy, setDpdpBusy] = useState(false);
  const [showDeleteBox, setShowDeleteBox] = useState(false);
  const [deleteConfirm, setDeleteConfirm] = useState(false);
  const [deleteReason, setDeleteReason] = useState("");
  const [privacyNotice, setPrivacyNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    try {
      const [sumData, appsData, attData, ivData, r2Data, offData, onbData] = await Promise.all([
        fetchCandidatePortalSummaryApi(),
        fetchCandidatePortalApplicationsApi(),
        fetchCandidateAptitudeAttemptsApi(),
        fetchCandidateInterviewsApi().catch(() => ({ interviews: [], available_slots: [] })),
        fetchCandidateAssessmentsApi().catch(() => []),
        fetchCandidateOffersApi().catch(() => []),
        fetchCandidateOnboardingApi().catch(() => []),
      ]);
      setSummary(sumData);
      setApplications(appsData);
      setAttempts(attData);
      setInterviews(ivData.interviews);
      setRound2Assessments(r2Data);
      setOffers(offData);
      setOnboardingList(onbData);
    } catch {
      setError("Unable to load Candidate Portal.");
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleLogout = async () => {
    await logout();
    navigate("/candidate/login");
  };

  const handleRecordConsent = async (accepted: boolean) => {
    try {
      await submitCandidateConsentApi({ consent_type: "data_use", accepted });
      await loadData();
    } catch {
      setError("Failed to update consent record.");
    }
  };

  const handleDownloadDpdpExport = async () => {
    setDpdpBusy(true);
    setError(null);
    setPrivacyNotice(null);
    try {
      const blob = await downloadCandidateDpdpExportApi();
      triggerBlobDownload(blob, "dpdp-personal-data.json");
      setPrivacyNotice("Downloaded your personal DPDP data export (JSON).");
    } catch {
      setError("Failed to export your personal DPDP data.");
    } finally {
      setDpdpBusy(false);
    }
  };

  const handleConfirmDeleteAccount = async () => {
    if (!deleteConfirm || !deleteReason.trim()) {
      setError("Confirm permanent deletion and provide a written reason.");
      return;
    }
    setDpdpBusy(true);
    setError(null);
    try {
      await requestCandidateDpdpDeletionApi({
        confirm: deleteConfirm,
        reason: deleteReason.trim(),
      });
      await logout({ skipRemote: true });
      navigate("/candidate/login");
    } catch {
      setError("Unable to process data deletion request.");
      setDpdpBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="border-b border-border bg-surface">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-4 py-3 sm:px-6">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary text-white">
              <i className="bi bi-person-badge-fill" aria-hidden="true" />
            </span>
            <div>
              <p className="text-sm font-semibold text-ink">Candidate Portal</p>
              <p className="text-xs text-ink-muted">
                {summary?.company.name || "Isolated Candidate Session"}
              </p>
            </div>
          </div>
          <Button variant="outline" size="sm" onClick={() => void handleLogout()}>
            Sign Out
          </Button>
        </div>
      </header>

      <main className="mx-auto max-w-5xl space-y-5 px-4 py-8 sm:px-6">
        {error && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-danger">
            {error}
          </div>
        )}
        {summary && (
          <>
            <Card>
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <CardTitle>Welcome, {summary.user.full_name}</CardTitle>
                    <CardDescription>
                      {summary.user.email} · Mobile: {summary.user.phone_masked || "Not provided"}
                    </CardDescription>
                  </div>
                  <div className="flex items-center gap-2">
                    <Button variant="outline" size="sm" asChild>
                      <Link to={`/careers/${summary.company.slug}`}>Browse Open Jobs</Link>
                    </Button>
                    <Badge variant="primary">Portal: CANDIDATE</Badge>
                  </div>
                </div>
              </CardHeader>
              <CardContent className="text-sm text-ink-secondary">
                {summary.phase_note}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>My Applications ({applications.length})</CardTitle>
                <CardDescription>
                  Live status timeline for applications submitted within this organization.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                {applications.length === 0 ? (
                  <p className="text-xs text-ink-muted">
                    No submitted applications found yet for your email inside {summary.company.name}.
                  </p>
                ) : (
                  applications.map((app) => (
                    <div
                      key={app.id}
                      className="rounded-lg border border-border bg-canvas p-3.5 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-sm font-bold text-ink">{app.job_title}</span>
                        <Badge variant="primary">{app.status}</Badge>
                      </div>
                      <p className="mt-1 text-ink-secondary">
                        Source: <code>{app.source_code}</code> · CV:{" "}
                        {app.has_cv ? app.cv_original_filename : "Not uploaded"}
                      </p>
                      {app.status_history.length > 0 && (
                        <ul className="mt-2 space-y-1 border-t border-border pt-2 text-[11px] text-ink-muted">
                          {app.status_history.map((h) => (
                            <li key={h.id}>
                              {h.from_status || "submitted"} &rarr; <strong>{h.to_status}</strong>
                              {h.reason ? ` (${h.reason})` : ""}
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  ))
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>My Proctored Aptitude Tests ({attempts.length})</CardTitle>
                <CardDescription>
                  Complete camera/mic/screen-share verification before starting timed assessments.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                {attempts.length === 0 ? (
                  <p className="text-xs text-ink-muted">
                    No aptitude test invitations assigned yet.
                  </p>
                ) : (
                  attempts.map((att) => (
                    <div
                      key={att.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-canvas p-3 text-xs"
                    >
                      <div>
                        <p className="font-semibold text-ink">{att.test_title}</p>
                        <p className="text-ink-secondary">
                          {att.job_title} · Status: <code>{att.status}</code> · Score:{" "}
                          {att.score_percentage}% · Integrity: {att.integrity_score}/100
                        </p>
                      </div>
                      <Button size="sm" asChild>
                        <Link to={`/candidate/aptitude/${att.id}`}>
                          {att.status === "invited"
                            ? "Open Proctored Test"
                            : att.status === "in_progress"
                              ? "Resume Test"
                              : "View Status"}
                        </Link>
                      </Button>
                    </div>
                  ))
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>My Round 1 AI Interviews ({interviews.length})</CardTitle>
                <CardDescription>
                  Select your preferred interview slot, reschedule once if needed, and complete your
                  consented AI Round 1 interview.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                {interviews.length === 0 ? (
                  <p className="text-xs text-ink-muted">
                    No Round 1 interview invitations scheduled yet.
                  </p>
                ) : (
                  interviews.map((iv) => (
                    <div
                      key={iv.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-canvas p-3 text-xs"
                    >
                      <div>
                        <p className="font-semibold text-ink">{iv.title}</p>
                        <p className="text-ink-secondary">
                          {iv.job_title} · Status: <code>{iv.status}</code> ·{" "}
                          {iv.scheduled_start_at
                            ? new Date(iv.scheduled_start_at).toLocaleString()
                            : "Slot pending"}
                          {iv.scorecard
                            ? ` · Score: ${iv.scorecard.weighted_total_score}%`
                            : ""}
                        </p>
                      </div>
                      <Button size="sm" asChild>
                        <Link to={`/candidate/interviews/${iv.id}`}>
                          {iv.can_book
                            ? "Choose Interview Slot"
                            : iv.status === "completed"
                              ? "View Scorecard"
                              : "Open Interview Room"}
                        </Link>
                      </Button>
                    </div>
                  ))
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>My Round 2 Coding &amp; Practical Tests ({round2Assessments.length})</CardTitle>
                <CardDescription>
                  Complete role-specific coding, debugging, real-time &amp; project tasks in Monaco
                  backed by isolated Judge0 scoring.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                {round2Assessments.length === 0 ? (
                  <p className="text-xs text-ink-muted">
                    No Round 2 coding or practical assessments assigned yet.
                  </p>
                ) : (
                  round2Assessments.map((r2) => (
                    <div
                      key={r2.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-canvas p-3 text-xs"
                    >
                      <div>
                        <p className="font-semibold text-ink">{r2.assessment_title}</p>
                        <p className="text-ink-secondary">
                          {r2.job_title} · Track: {r2.role_track_label} · Status:{" "}
                          <code>{r2.status}</code>
                          {r2.submitted_at ? ` · Score: ${r2.total_score}%` : ""}
                        </p>
                      </div>
                      <Button size="sm" asChild>
                        <Link to={`/candidate/assessments/${r2.id}`}>
                          {r2.submitted_at ? "View Round 2 Result" : "Open Coding Workspace"}
                        </Link>
                      </Button>
                    </div>
                  ))
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <CardTitle>
                      My Offers &amp; Onboarding ({offers.length})
                    </CardTitle>
                    <CardDescription>
                      Review official offer letters, accept via Passkey or decline with reason, and
                      upload 7 onboarding documents.
                    </CardDescription>
                  </div>
                  <Button size="sm" asChild>
                    <Link to="/candidate/offers">Open Offers &amp; Onboarding</Link>
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                {offers.length === 0 ? (
                  <p className="text-ink-muted">No offer letters released yet.</p>
                ) : (
                  offers.map((off) => (
                    <div
                      key={off.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-canvas p-3"
                    >
                      <div>
                        <p className="font-semibold text-ink">{off.designation}</p>
                        <p className="text-ink-secondary">
                          {off.job_title} · Joining {off.joining_date} · Valid {off.validity_days}d
                        </p>
                      </div>
                      <Badge variant={off.status === "accepted" ? "success" : "primary"}>
                        {off.status}
                      </Badge>
                    </div>
                  ))
                )}
                {onboardingList.length > 0 && (
                  <p className="text-ink-secondary">
                    Onboarding Trackers: {onboardingList.length} active checklist(s)
                  </p>
                )}
              </CardContent>
            </Card>

            <SecurityEnrollmentCard
              title="Candidate Passkey &amp; Authenticator Security"
              description="Register a Passkey (fingerprint, face, or device PIN) for quick sign-in and offer acceptance."
            />

            <Card>
              <CardHeader>
                <CardTitle>DPDP Act 2023 Consent History</CardTitle>
                <CardDescription>
                  Explicit consent ledger stored per company tenant.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" onClick={() => void handleRecordConsent(true)}>
                    Confirm Data Use Consent
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => void handleRecordConsent(false)}
                  >
                    Withdraw Data Use Consent
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={dpdpBusy}
                    onClick={() => void handleDownloadDpdpExport()}
                  >
                    {dpdpBusy ? "Preparing Export..." : "Download My Personal Data (JSON)"}
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => setShowDeleteBox((prev) => !prev)}
                  >
                    {showDeleteBox ? "Cancel Deletion Request" : "Request Account & Data Deletion"}
                  </Button>
                </div>
                {privacyNotice && (
                  <div
                    role="status"
                    className="rounded-lg border border-primary-border bg-primary-pale p-3 text-xs text-primary-deep"
                  >
                    {privacyNotice}
                  </div>
                )}
                {showDeleteBox && (
                  <div className="space-y-3 rounded-lg border border-red-200 bg-red-50/70 p-3 text-xs">
                    <p className="font-semibold text-danger">
                      Permanent DPDP Act 2023 Erasure &amp; Account Anonymization
                    </p>
                    <p className="text-ink-secondary">
                      This will irreversibly anonymize your personal profile, revoke portal login,
                      and purge uploaded CV, KYC documents, ID photos, and media files.
                    </p>
                    <label className="flex items-start gap-2 text-ink">
                      <input
                        type="checkbox"
                        checked={deleteConfirm}
                        onChange={(e) => setDeleteConfirm(e.target.checked)}
                        className="mt-0.5 h-4 w-4 rounded border-border"
                      />
                      <span>
                        I confirm permanent anonymization and deletion of my personal data and
                        uploads.
                      </span>
                    </label>
                    <div className="space-y-1">
                      <label htmlFor="dpdp-delete-reason" className="font-medium text-ink">
                        Written Reason
                      </label>
                      <Textarea
                        id="dpdp-delete-reason"
                        rows={2}
                        placeholder="e.g. Withdrawing application and requesting full DPDP erasure."
                        value={deleteReason}
                        onChange={(e) => setDeleteReason(e.target.value)}
                      />
                    </div>
                    <Button
                      type="button"
                      size="sm"
                      disabled={dpdpBusy}
                      onClick={() => void handleConfirmDeleteAccount()}
                    >
                      {dpdpBusy ? "Processing Deletion..." : "Confirm & Delete My Data"}
                    </Button>
                  </div>
                )}
                <ul className="space-y-2 text-xs">
                  {(summary.consents || []).map((c) => (
                    <li
                      key={c.id}
                      className="flex items-center justify-between rounded border border-border bg-canvas px-3 py-2"
                    >
                      <span>
                        <strong>{c.consent_type}</strong> ({c.policy_version})
                      </span>
                      <Badge variant={c.accepted ? "success" : "warning"}>
                        {c.accepted ? "Accepted" : "Withdrawn"}
                      </Badge>
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          </>
        )}
      </main>
      {summary?.company?.slug && <ChatbotWidget companySlug={summary.company.slug} />}
    </div>
  );
}
