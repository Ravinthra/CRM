import { startAuthentication } from "@simplewebauthn/browser";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { BlurFade } from "@/components/magicui/blur-fade";
import { OfferLetterPreview } from "@/components/OfferLetterPreview";
import { SecurityEnrollmentCard } from "@/components/SecurityEnrollmentCard";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  beginCandidateOfferPasskeyApi,
  downloadCandidateOfferPdfApi,
  fetchCandidateOffersApi,
  fetchCandidateOnboardingApi,
  respondCandidateOfferApi,
  uploadCandidateOnboardingDocApi,
  type OfferLetterCandidateRecord,
  type OnboardingDocumentRecord,
  type OnboardingRecordItem,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { triggerBlobDownload } from "@/lib/utils";

const inrFmt = new Intl.NumberFormat("en-IN");
function formatInr(amount: number): string {
  return `INR ${inrFmt.format(amount)}`;
}

export function CandidateOfferPage() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const [offers, setOffers] = useState<OfferLetterCandidateRecord[]>([]);
  const [onboardingList, setOnboardingList] = useState<OnboardingRecordItem[]>([]);
  const [declineReasonByOffer, setDeclineReasonByOffer] = useState<Record<string, string>>({});
  const [declineOpenByOffer, setDeclineOpenByOffer] = useState<Record<string, boolean>>({});

  const [filesByDoc, setFilesByDoc] = useState<Record<string, File | null>>({});
  const [refByDoc, setRefByDoc] = useState<Record<string, string>>({});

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
      const [offList, onbList] = await Promise.all([
        fetchCandidateOffersApi(),
        fetchCandidateOnboardingApi(),
      ]);
      if (epoch !== epochRef.current) return;
      setOffers(offList);
      setOnboardingList(onbList);
    } catch {
      if (epoch !== epochRef.current) return;
      setError("Unable to load your offer letters and onboarding checklist.");
    } finally {
      if (epoch === epochRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleAcceptWithPasskey = async (offerId: string) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const challenge = await beginCandidateOfferPasskeyApi(offerId);
      const credential = await startAuthentication({ optionsJSON: challenge.options });
      const res = await respondCandidateOfferApi(offerId, {
        action: "accept",
        challenge_id: challenge.challenge_id,
        credential,
      });
      setNotice(
        res.offer.status === "accepted"
          ? "Offer accepted cleanly with Passkey! Your 7-document onboarding checklist is now active below."
          : "Offer response saved."
      );
      await loadData();
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        (err instanceof Error
          ? err.message
          : "Passkey offer confirmation failed. Register a passkey first if needed.");
      setError(typeof detail === "string" ? detail : "Passkey offer confirmation failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleDeclineOffer = async (offerId: string) => {
    const declineReason = (declineReasonByOffer[offerId] || "").trim();
    if (!declineReason) {
      setError("Please provide a written reason when declining your offer.");
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await respondCandidateOfferApi(offerId, {
        action: "decline",
        decline_reason: declineReason,
      });
      setNotice("Offer declined and recorded.");
      await loadData();
    } catch {
      setError("Could not decline offer (ensure a written reason is provided).");
    } finally {
      setBusy(false);
    }
  };

  const handleDownloadPdf = async (offerId: string) => {
    setError(null);
    try {
      const blob = await downloadCandidateOfferPdfApi(offerId);
      triggerBlobDownload(blob, `offer-${offerId.slice(0, 8)}.pdf`);
    } catch {
      setError("Unable to download Offer PDF.");
    }
  };

  const handleUploadDoc = async (doc: OnboardingDocumentRecord) => {
    const file = filesByDoc[doc.id];
    if (!file) {
      setError(`Choose a PDF/PNG/JPG file for ${doc.doc_type_label}.`);
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const formData = new FormData();
      formData.append("file", file);
      const refVal = (refByDoc[doc.id] || "").trim();
      if (refVal) {
        formData.append("sensitive_reference", refVal);
      }
      const updated = await uploadCandidateOnboardingDocApi(doc.id, formData);
      setOnboardingList((prev) =>
        prev.map((rec) => ({
          ...rec,
          documents: rec.documents.map((d) => (d.id === updated.id ? updated : d)),
        }))
      );
      setFilesByDoc((prev) => ({ ...prev, [doc.id]: null }));
      setNotice(`${updated.doc_type_label} uploaded cleanly for HR verification.`);
    } catch {
      setError("Upload failed. Ensure file is PDF/PNG/JPG under 10 MB with valid file signature.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="border-b border-border bg-surface">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary text-white">
              <i className="bi bi-file-earmark-check-fill" aria-hidden="true" />
            </span>
            <div>
              <p className="text-sm font-semibold text-ink">My Offers &amp; Onboarding</p>
              <p className="text-xs text-ink-muted">
                Review CTC breakup, confirm offer acceptance via Passkey, and upload onboarding docs.
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Button variant="outline" size="sm" asChild>
              <Link to="/candidate">Back to Candidate Home</Link>
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                void logout().then(() => navigate("/candidate/login"));
              }}
            >
              Sign Out
            </Button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-5xl space-y-6 px-4 py-6 sm:px-6">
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

        {((user?.passkey_count || 0) === 0 || offers.some((o) => o.status === "sent")) && (
          <SecurityEnrollmentCard
            compact
            title="Passkey Verification for Offer Acceptance"
            description="Enroll a device passkey (fingerprint, face, or PIN) once below before accepting an approved offer."
          />
        )}

        <BlurFade delay={0.03}>
          <Card>
            <CardHeader>
              <CardTitle>Formal Offers Received ({offers.length})</CardTitle>
              <CardDescription>
                Accepting an offer requires Passkey verification and records timestamp, device &amp; IP.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4 text-xs">
              {loading ? (
                <p className="text-ink-muted">Loading your offers...</p>
              ) : offers.length === 0 ? (
                <p className="text-ink-muted">No approved offers have been shared with you yet.</p>
              ) : (
                offers.map((offer) => (
                  <div
                    key={offer.id}
                    className="rounded-xl border border-border bg-surface p-4 space-y-3"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <p className="text-sm font-bold text-ink">
                          {offer.designation} — {offer.company_name}
                        </p>
                        <p className="text-ink-secondary">
                          {offer.job_title} · {offer.work_location} · Joining{" "}
                          {offer.joining_date} · Probation {offer.probation_months} months
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge variant="primary">{formatInr(offer.annual_ctc_inr)} / yr</Badge>
                        <Badge
                          variant={
                            offer.status === "accepted"
                              ? "success"
                              : offer.status === "sent"
                                ? "primary"
                                : "danger"
                          }
                        >
                          {offer.status}
                        </Badge>
                        {offer.has_pdf && (
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => void handleDownloadPdf(offer.id)}
                          >
                            Download Offer PDF
                          </Button>
                        )}
                      </div>
                    </div>

                    <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                      {Object.entries(offer.ctc_breakup || {}).map(([k, v]) => (
                        <div key={k} className="rounded border border-border bg-canvas px-3 py-2">
                          <p className="text-[11px] uppercase text-ink-muted">
                            {k.replace(/_inr$/, "").replace(/_/g, " ")}
                          </p>
                          <p className="font-semibold text-ink">{formatInr(v)}</p>
                        </div>
                      ))}
                    </div>

                    <OfferLetterPreview
                      companyName={offer.company_name}
                      designation={offer.designation}
                      workLocation={offer.work_location}
                      joiningDate={offer.joining_date}
                      probationMonths={offer.probation_months}
                      validityDays={offer.validity_days}
                      annualCtcInr={offer.annual_ctc_inr}
                      ctcBreakup={offer.ctc_breakup}
                      termsAndConditions={offer.terms_and_conditions}
                    />

                    {offer.status === "accepted" && (
                      <div className="rounded-lg border border-emerald-200 bg-emerald-50/70 p-2.5 text-[11px] text-emerald-800">
                        Accepted with Passkey
                        {offer.accepted_at
                          ? ` on ${new Date(offer.accepted_at).toLocaleString()}`
                          : ""}
                        {offer.accepted_device ? ` · Device: ${offer.accepted_device}` : ""}
                      </div>
                    )}

                    {offer.status === "sent" && (
                      <div className="rounded-lg border border-primary-border bg-primary-pale/30 p-3 space-y-3">
                        <p className="font-semibold text-primary-deep">
                          Confirm Offer Response with Passkey (Valid {offer.validity_days} days
                          {offer.expires_at
                            ? `, expires ${new Date(offer.expires_at).toLocaleDateString()}`
                            : ""}
                          )
                        </p>
                        <div className="flex flex-wrap items-center gap-2">
                          <Button
                            size="sm"
                            disabled={busy}
                            onClick={() => void handleAcceptWithPasskey(offer.id)}
                          >
                            <i className="bi bi-fingerprint mr-1.5" aria-hidden="true" />
                            Accept Offer with Passkey
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            className="border-red-300 text-danger hover:bg-red-50 hover:text-danger"
                            onClick={() =>
                              setDeclineOpenByOffer((prev) => ({
                                ...prev,
                                [offer.id]: !prev[offer.id],
                              }))
                            }
                          >
                            Decline Offer
                          </Button>
                        </div>

                        {declineOpenByOffer[offer.id] && (
                          <div className="space-y-2 border-t border-border pt-2">
                            <Label htmlFor={`decline-${offer.id}`}>
                              Written Reason for Declining Offer
                            </Label>
                            <Textarea
                              id={`decline-${offer.id}`}
                              rows={2}
                              value={declineReasonByOffer[offer.id] || ""}
                              onChange={(e) =>
                                setDeclineReasonByOffer((prev) => ({
                                  ...prev,
                                  [offer.id]: e.target.value,
                                }))
                              }
                              placeholder="Share why you are declining this offer..."
                            />
                            <Button
                              size="sm"
                              variant="outline"
                              className="border-red-300 text-danger hover:bg-red-50 hover:text-danger"
                              disabled={busy}
                              onClick={() => void handleDeclineOffer(offer.id)}
                            >
                              Confirm Decline Offer
                            </Button>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </BlurFade>

        {onboardingList.map((rec) => (
          <Card key={rec.id}>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle>
                    Onboarding Documents — {rec.designation} ({rec.job_title})
                  </CardTitle>
                  <CardDescription>
                    Expected Joining: {rec.expected_joining_date} · Upload all 7 mandatory documents.
                  </CardDescription>
                </div>
                <Badge variant={rec.joining_status === "joined" ? "success" : "primary"}>
                  Joining: {rec.joining_status}
                </Badge>
              </div>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              {rec.documents.map((doc) => (
                <div
                  key={doc.id}
                  className="rounded-lg border border-border bg-canvas p-3 space-y-2"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="font-semibold text-ink">{doc.doc_type_label}</p>
                      <p className="text-[11px] text-ink-secondary">
                        {doc.has_file
                          ? `Uploaded: ${doc.original_filename}`
                          : "No document uploaded yet"}
                        {doc.masked_reference ? ` · Saved Ref: ${doc.masked_reference}` : ""}
                      </p>
                      {doc.status === "rejected" && doc.verification_reason && (
                        <p className="mt-1 font-medium text-danger">
                          HR Feedback (Re-upload Required): {doc.verification_reason}
                        </p>
                      )}
                    </div>
                    <Badge
                      variant={
                        doc.status === "verified"
                          ? "success"
                          : doc.status === "rejected"
                            ? "danger"
                            : doc.status === "uploaded"
                              ? "primary"
                              : "neutral"
                      }
                    >
                      {doc.status}
                    </Badge>
                  </div>

                  {doc.status !== "verified" && (
                    <div className="flex flex-wrap items-center gap-2 border-t border-border pt-2">
                      <Input
                        aria-label={`Choose file for ${doc.doc_type_label}`}
                        type="file"
                        accept=".pdf,.png,.jpg,.jpeg"
                        className="h-9 max-w-xs bg-surface text-xs"
                        onChange={(e) => {
                          const picked = e.target.files?.[0] || null;
                          setFilesByDoc((prev) => ({ ...prev, [doc.id]: picked }));
                        }}
                      />
                      <Input
                        aria-label={`Reference ID or bank number for ${doc.doc_type_label}`}
                        className="h-9 w-56"
                        placeholder="Optional ID / Bank Ref (encrypted)"
                        value={refByDoc[doc.id] || ""}
                        onChange={(e) =>
                          setRefByDoc((prev) => ({ ...prev, [doc.id]: e.target.value }))
                        }
                      />
                      <Button
                        size="sm"
                        disabled={busy}
                        onClick={() => void handleUploadDoc(doc)}
                      >
                        {doc.status === "rejected" ? "Re-upload Document" : "Upload Document"}
                      </Button>
                    </div>
                  )}
                </div>
              ))}
            </CardContent>
          </Card>
        ))}
      </main>
    </div>
  );
}
