import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";

import { BlurFade } from "@/components/magicui/blur-fade";
import { OfferLetterPreview } from "@/components/OfferLetterPreview";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  approveOfferApi,
  createOfferDraftApi,
  createOfferTemplateApi,
  downloadOfferPdfApi,
  fetchCompanyApplicationsApi,
  fetchNextBestCandidatesApi,
  fetchOffersApi,
  fetchOfferTemplatesApi,
  runOfferExpirySweepApi,
  sendApprovedOfferApi,
  submitOfferForApprovalApi,
  updateOfferDraftApi,
  type ApplicationRecord,
  type NextBestCandidateRecord,
  type OfferLetterStaffRecord,
  type OfferStatusValue,
  type OfferTemplateRecord,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { triggerBlobDownload } from "@/lib/utils";

const inrFmt = new Intl.NumberFormat("en-IN");
function formatInr(amount: number): string {
  return `INR ${inrFmt.format(amount)}`;
}

function offerStatusVariant(
  status: OfferStatusValue
): "primary" | "success" | "warning" | "danger" | "neutral" {
  switch (status) {
    case "accepted":
      return "success";
    case "sent":
    case "approved":
      return "primary";
    case "pending_approval":
    case "draft":
      return "warning";
    case "declined":
    case "expired":
      return "danger";
    default:
      return "neutral";
  }
}

export function OffersPage() {
  const { user, hasPermission } = useAuth();
  const [searchParams] = useSearchParams();
  const initialAppParam = searchParams.get("application_id") || "";

  const canCreate = hasPermission("offers.create");
  const canUpdate = hasPermission("offers.update");
  const canApprove = hasPermission("offers.approve");

  const [templates, setTemplates] = useState<OfferTemplateRecord[]>([]);
  const [offers, setOffers] = useState<OfferLetterStaffRecord[]>([]);
  const [applications, setApplications] = useState<ApplicationRecord[]>([]);
  const [selectedOfferId, setSelectedOfferId] = useState<string>("");

  const [nextCandidates, setNextCandidates] = useState<NextBestCandidateRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Composer form (Create Draft Offer)
  const [composerOpen, setComposerOpen] = useState(false);
  const [templateFormOpen, setTemplateFormOpen] = useState(false);

  const [applicationId, setApplicationId] = useState(initialAppParam);
  const [templateId, setTemplateId] = useState("");
  const [designation, setDesignation] = useState("");
  const [workLocation, setWorkLocation] = useState("Bengaluru (Hybrid)");
  const [joiningDate, setJoiningDate] = useState(() => {
    const dt = new Date();
    dt.setDate(dt.getDate() + 21);
    return dt.toISOString().slice(0, 10);
  });
  const [probationMonths, setProbationMonths] = useState("6");
  const [validityDays, setValidityDays] = useState("7");
  const [annualCtc, setAnnualCtc] = useState("2400000");
  const [basicCtc, setBasicCtc] = useState("960000");
  const [hraCtc, setHraCtc] = useState("480000");
  const [pfCtc, setPfCtc] = useState("144000");
  const [bonusCtc, setBonusCtc] = useState("240000");
  const [specialCtc, setSpecialCtc] = useState("576000");
  const [terms, setTerms] = useState("");

  // New Template Form
  const [tplName, setTplName] = useState("");
  const [tplDesignation, setTplDesignation] = useState("");
  const [tplHtmlBody, setTplHtmlBody] = useState(
    "<p>Dear {{candidate_name}}, welcome to {{company_name}} as {{designation}} in {{work_location}} starting {{joining_date}} at {{annual_ctc_inr}}.</p>"
  );
  const [tplTerms, setTplTerms] = useState(
    "1. Probation 6 months.\n2. Notice period 60 days.\n3. Onboarding document verification required."
  );

  // Editable Draft location / CTC state
  const [editLocation, setEditLocation] = useState("");
  const [editJoiningDate, setEditJoiningDate] = useState("");
  const [editValidityDays, setEditValidityDays] = useState("7");
  const editDirtyRef = useRef(false);
  const epochRef = useRef(0);

  const loadData = useCallback(async () => {
    const epoch = ++epochRef.current;
    setLoading(true);
    setError(null);
    try {
      const [tpls, offList, appsList] = await Promise.all([
        fetchOfferTemplatesApi(),
        fetchOffersApi(),
        fetchCompanyApplicationsApi().catch(() => [] as ApplicationRecord[]),
      ]);
      if (epoch !== epochRef.current) return;
      setTemplates(tpls);
      setOffers(offList);
      setApplications(appsList);
      if (tpls.length > 0) {
        setTemplateId((prev) => prev || tpls[0].id);
      }
      if (offList.length > 0) {
        setSelectedOfferId((prev) => prev || offList[0].id);
      }
      if (!applicationId && appsList.length > 0) {
        const preferred =
          appsList.find((a) => a.status === "selected") ||
          appsList.find((a) => !["rejected", "not_qualified", "joined"].includes(a.status)) ||
          appsList[0];
        if (preferred) {
          setApplicationId(preferred.id);
          setDesignation((prev) => prev || preferred.job_title);
        }
      }
    } catch {
      if (epoch !== epochRef.current) return;
      setError("Unable to load offer templates and offer queue.");
    } finally {
      if (epoch === epochRef.current) setLoading(false);
    }
  }, [applicationId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const selectedOffer = useMemo(
    () => offers.find((o) => o.id === selectedOfferId) || offers[0] || null,
    [offers, selectedOfferId]
  );

  useEffect(() => {
    if (!selectedOffer) return;
    if (!editDirtyRef.current) {
      setEditLocation(selectedOffer.work_location);
      setEditJoiningDate(selectedOffer.joining_date);
      setEditValidityDays(String(selectedOffer.validity_days));
    }
  }, [selectedOffer]);

  const recalcBreakupFromCtc = (totalStr: string) => {
    setAnnualCtc(totalStr);
    const total = Number(totalStr) || 0;
    if (total > 0) {
      const b = Math.round(total * 0.4);
      const h = Math.round(total * 0.2);
      const p = Math.round(total * 0.06);
      const bon = Math.round(total * 0.1);
      const sp = total - (b + h + p + bon);
      setBasicCtc(String(b));
      setHraCtc(String(h));
      setPfCtc(String(p));
      setBonusCtc(String(bon));
      setSpecialCtc(String(sp));
    }
  };

  const ctcSum =
    (Number(basicCtc) || 0) +
    (Number(hraCtc) || 0) +
    (Number(pfCtc) || 0) +
    (Number(bonusCtc) || 0) +
    (Number(specialCtc) || 0);

  const handleCreateTemplate = async (e: FormEvent) => {
    e.preventDefault();
    if (!tplName.trim()) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const created = await createOfferTemplateApi({
        name: tplName.trim(),
        designation: tplDesignation.trim(),
        html_body: tplHtmlBody,
        terms_and_conditions: tplTerms,
        default_probation_months: 6,
      });
      setTemplates((prev) => [created, ...prev]);
      setTemplateId(created.id);
      setTplName("");
      setTemplateFormOpen(false);
      setNotice(`Offer template "${created.name}" created.`);
    } catch {
      setError("Failed to create offer template.");
    } finally {
      setBusy(false);
    }
  };

  const handleCreateOffer = async (e: FormEvent) => {
    e.preventDefault();
    if (!applicationId) {
      setError("Select a candidate application before drafting an offer.");
      return;
    }
    if (ctcSum !== Number(annualCtc)) {
      setError(
        `CTC breakup (${formatInr(ctcSum)}) must match Annual CTC (${formatInr(Number(annualCtc))}).`
      );
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const created = await createOfferDraftApi({
        application_id: applicationId,
        template_id: templateId || null,
        designation: designation.trim() || "Engineering Role",
        work_location: workLocation.trim(),
        joining_date: joiningDate,
        annual_ctc_inr: Number(annualCtc),
        ctc_breakup: {
          basic_salary_inr: Number(basicCtc),
          hra_inr: Number(hraCtc),
          employer_pf_inr: Number(pfCtc),
          performance_bonus_inr: Number(bonusCtc),
          special_allowance_inr: Number(specialCtc),
        },
        probation_months: Number(probationMonths) || 6,
        validity_days: Number(validityDays) || 7,
        terms_and_conditions: terms,
      });
      setOffers((prev) => [created, ...prev]);
      setSelectedOfferId(created.id);
      setComposerOpen(false);
      setNotice(`Draft offer created for ${created.candidate_name}. Submit for HR Manager approval.`);
    } catch {
      setError("Could not draft offer letter. Verify application scope & valid CTC fields.");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveDraftEdit = async () => {
    if (!selectedOffer) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await updateOfferDraftApi(selectedOffer.id, {
        work_location: editLocation.trim(),
        joining_date: editJoiningDate,
        validity_days: Number(editValidityDays) || 7,
      });
      editDirtyRef.current = false;
      setOffers((prev) => prev.map((o) => (o.id === updated.id ? updated : o)));
      setNotice("Offer draft details saved.");
    } catch {
      setError("Failed to update draft offer (requires offers.update and unapproved status).");
    } finally {
      setBusy(false);
    }
  };

  const handleSubmitApproval = async (offer: OfferLetterStaffRecord) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await submitOfferForApprovalApi(offer.id);
      setOffers((prev) => prev.map((o) => (o.id === updated.id ? updated : o)));
      setNotice("Submitted for HR Manager approval.");
    } catch {
      setError("Unable to submit offer for approval.");
    } finally {
      setBusy(false);
    }
  };

  const handleApproveOffer = async (offer: OfferLetterStaffRecord, sendNow: boolean) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await approveOfferApi(offer.id, sendNow);
      setOffers((prev) => prev.map((o) => (o.id === updated.id ? updated : o)));
      setNotice(
        sendNow
          ? `Offer approved, PDF generated (${updated.pdf_render_mode}), and dispatched to Candidate Portal.`
          : `Offer approved and PDF generated (${updated.pdf_render_mode}). Ready to send.`
      );
    } catch {
      setError("Offer approval failed (requires HR Manager / Admin offers.approve permission).");
    } finally {
      setBusy(false);
    }
  };

  const handleSendApproved = async (offer: OfferLetterStaffRecord) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await sendApprovedOfferApi(offer.id);
      setOffers((prev) => prev.map((o) => (o.id === updated.id ? updated : o)));
      setNotice("Approved offer letter sent to candidate.");
    } catch {
      setError("Could not send offer (HR Manager approval required first).");
    } finally {
      setBusy(false);
    }
  };

  const handleDownloadPdf = async (offer: OfferLetterStaffRecord) => {
    setError(null);
    try {
      const blob = await downloadOfferPdfApi(offer.id);
      triggerBlobDownload(blob, `offer-${offer.id.slice(0, 8)}.pdf`);
    } catch {
      setError("Offer PDF download failed. Approve offer first to render the PDF.");
    }
  };

  const handleExpirySweep = async () => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await runOfferExpirySweepApi();
      setNotice(
        `Validity sweep completed: ${res.reminded_count} day-5 reminder(s), ${res.expired_count} offer(s) expired.`
      );
      await loadData();
    } catch {
      setError("Unable to run offer validity/expiry sweep.");
    } finally {
      setBusy(false);
    }
  };

  const handleLoadNextCandidates = async (offer: OfferLetterStaffRecord) => {
    setError(null);
    try {
      const res = await fetchNextBestCandidatesApi(offer.job_id, offer.candidate_id);
      setNextCandidates(res.suggestions);
      setNotice(`Loaded ${res.suggestions.length} ranked backup candidate(s) for ${offer.job_title}.`);
    } catch {
      setError("Unable to fetch next-best replacement candidates.");
    }
  };

  return (
    <div className="space-y-6">
      <BlurFade delay={0.03}>
        <Card className="border-primary-border bg-primary-pale/30">
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <CardTitle>Offer Letters &amp; Compensation (INR CTC)</CardTitle>
                <CardDescription>
                  Encrypted annual INR CTC breakups, HR Manager approval gates, WeasyPrint/PDF
                  generation, and 7-day validity reminders.
                </CardDescription>
              </div>
              <div className="flex flex-wrap gap-2">
                {canUpdate && (
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={busy}
                    onClick={() => void handleExpirySweep()}
                  >
                    Run Day-5 / Expiry Sweep
                  </Button>
                )}
                {canCreate && (
                  <>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => setTemplateFormOpen((v) => !v)}
                    >
                      {templateFormOpen ? "Close Template Form" : "New Offer Template"}
                    </Button>
                    <Button size="sm" onClick={() => setComposerOpen((v) => !v)}>
                      {composerOpen ? "Close Offer Composer" : "Draft Offer Letter"}
                    </Button>
                  </>
                )}
              </div>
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

      {templateFormOpen && canCreate && (
        <Card>
          <CardHeader>
            <CardTitle>Create Reusable Offer Template</CardTitle>
            <CardDescription>
              Templates support placeholders like <code>{"{{candidate_name}}"}</code> and{" "}
              <code>{"{{annual_ctc_inr}}"}</code>.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form className="space-y-3" onSubmit={handleCreateTemplate}>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <Label htmlFor="tpl-name">Template Name</Label>
                  <Input
                    id="tpl-name"
                    value={tplName}
                    onChange={(e) => setTplName(e.target.value)}
                    placeholder="e.g., Leadership Annual Offer"
                    required
                  />
                </div>
                <div>
                  <Label htmlFor="tpl-desig">Default Designation</Label>
                  <Input
                    id="tpl-desig"
                    value={tplDesignation}
                    onChange={(e) => setTplDesignation(e.target.value)}
                    placeholder="Senior Engineer"
                  />
                </div>
              </div>
              <div>
                <Label htmlFor="tpl-html">Offer Letter Body (HTML/Text)</Label>
                <Textarea
                  id="tpl-html"
                  rows={3}
                  value={tplHtmlBody}
                  onChange={(e) => setTplHtmlBody(e.target.value)}
                  required
                />
              </div>
              <div>
                <Label htmlFor="tpl-terms">Standard Terms &amp; Conditions</Label>
                <Textarea
                  id="tpl-terms"
                  rows={3}
                  value={tplTerms}
                  onChange={(e) => setTplTerms(e.target.value)}
                  required
                />
              </div>
              <Button type="submit" size="sm" disabled={busy}>
                Save Offer Template
              </Button>
            </form>
          </CardContent>
        </Card>
      )}

      {composerOpen && canCreate && (
        <Card>
          <CardHeader>
            <CardTitle>Draft New Candidate Offer</CardTitle>
            <CardDescription>
              Offers remain in Draft until submitted and approved by an HR Manager.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form className="space-y-4" onSubmit={handleCreateOffer}>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <Label htmlFor="offer-app">Candidate Application</Label>
                  <select
                    id="offer-app"
                    className="mt-1 w-full rounded-md border border-border bg-surface px-3 py-2 text-sm text-ink"
                    value={applicationId}
                    onChange={(e) => {
                      const id = e.target.value;
                      setApplicationId(id);
                      const found = applications.find((a) => a.id === id);
                      if (found && !designation) setDesignation(found.job_title);
                    }}
                    required
                  >
                    <option value="">Select candidate application...</option>
                    {applications.map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.candidate_name} — {a.job_title} ({a.status})
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <Label htmlFor="offer-tpl">Offer Template</Label>
                  <select
                    id="offer-tpl"
                    className="mt-1 w-full rounded-md border border-border bg-surface px-3 py-2 text-sm text-ink"
                    value={templateId}
                    onChange={(e) => setTemplateId(e.target.value)}
                  >
                    {templates.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
                <div>
                  <Label htmlFor="offer-designation">Designation</Label>
                  <Input
                    id="offer-designation"
                    value={designation}
                    onChange={(e) => setDesignation(e.target.value)}
                    placeholder="Senior Python Engineer"
                    required
                  />
                </div>
                <div>
                  <Label htmlFor="offer-location">Work Location</Label>
                  <Input
                    id="offer-location"
                    value={workLocation}
                    onChange={(e) => setWorkLocation(e.target.value)}
                    required
                  />
                </div>
                <div>
                  <Label htmlFor="offer-joining">Joining Date</Label>
                  <Input
                    id="offer-joining"
                    type="date"
                    value={joiningDate}
                    onChange={(e) => setJoiningDate(e.target.value)}
                    required
                  />
                </div>
                <div>
                  <Label htmlFor="offer-validity">Validity (Days)</Label>
                  <Input
                    id="offer-validity"
                    type="number"
                    min={1}
                    max={60}
                    value={validityDays}
                    onChange={(e) => setValidityDays(e.target.value)}
                    required
                  />
                </div>
              </div>

              <div className="rounded-lg border border-border bg-canvas p-3 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-xs font-semibold text-ink">
                    Annual INR CTC &amp; Encrypted Breakup (Components must sum to Total CTC)
                  </p>
                  <Badge variant={ctcSum === Number(annualCtc) ? "success" : "danger"}>
                    Sum: {formatInr(ctcSum)} / {formatInr(Number(annualCtc) || 0)}
                  </Badge>
                </div>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3 lg:grid-cols-6">
                  <div>
                    <Label htmlFor="ctc-total">Total CTC (INR)</Label>
                    <Input
                      id="ctc-total"
                      type="number"
                      min={100000}
                      value={annualCtc}
                      onChange={(e) => recalcBreakupFromCtc(e.target.value)}
                      required
                    />
                  </div>
                  <div>
                    <Label htmlFor="ctc-basic">Basic Salary</Label>
                    <Input
                      id="ctc-basic"
                      type="number"
                      value={basicCtc}
                      onChange={(e) => setBasicCtc(e.target.value)}
                    />
                  </div>
                  <div>
                    <Label htmlFor="ctc-hra">HRA</Label>
                    <Input
                      id="ctc-hra"
                      type="number"
                      value={hraCtc}
                      onChange={(e) => setHraCtc(e.target.value)}
                    />
                  </div>
                  <div>
                    <Label htmlFor="ctc-pf">Employer PF</Label>
                    <Input
                      id="ctc-pf"
                      type="number"
                      value={pfCtc}
                      onChange={(e) => setPfCtc(e.target.value)}
                    />
                  </div>
                  <div>
                    <Label htmlFor="ctc-bonus">Performance Bonus</Label>
                    <Input
                      id="ctc-bonus"
                      type="number"
                      value={bonusCtc}
                      onChange={(e) => setBonusCtc(e.target.value)}
                    />
                  </div>
                  <div>
                    <Label htmlFor="ctc-special">Special Allowance</Label>
                    <Input
                      id="ctc-special"
                      type="number"
                      value={specialCtc}
                      onChange={(e) => setSpecialCtc(e.target.value)}
                    />
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
                <div>
                  <Label htmlFor="offer-probation">Probation (Months)</Label>
                  <Input
                    id="offer-probation"
                    type="number"
                    min={0}
                    max={24}
                    value={probationMonths}
                    onChange={(e) => setProbationMonths(e.target.value)}
                  />
                </div>
                <div className="sm:col-span-3">
                  <Label htmlFor="offer-terms">Custom Terms (optional; defaults to template)</Label>
                  <Input
                    id="offer-terms"
                    value={terms}
                    onChange={(e) => setTerms(e.target.value)}
                    placeholder="Leave blank to inherit selected template terms"
                  />
                </div>
              </div>

              <Button type="submit" disabled={busy}>
                Create Encrypted Offer Draft
              </Button>
            </form>
          </CardContent>
        </Card>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <Card className="min-w-0 lg:col-span-4">
          <CardHeader>
            <CardTitle>Company Offers ({offers.length})</CardTitle>
            <CardDescription>Select an offer to review CTC, approve, or download PDF.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2">
            {loading ? (
              <p className="text-xs text-ink-muted">Loading offers...</p>
            ) : offers.length === 0 ? (
              <p className="text-xs text-ink-muted">
                No offers drafted yet. Use Draft Offer Letter above to create one.
              </p>
            ) : (
              offers.map((off) => (
                <button
                  key={off.id}
                  type="button"
                  onClick={() => {
                    editDirtyRef.current = false;
                    setSelectedOfferId(off.id);
                    setNextCandidates([]);
                  }}
                  className={`w-full rounded-lg border p-3 text-left text-xs transition ${
                    selectedOffer?.id === off.id
                      ? "border-primary bg-primary-pale/50"
                      : "border-border bg-surface hover:bg-canvas"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-ink">{off.candidate_name}</span>
                    <Badge variant={offerStatusVariant(off.status)}>{off.status}</Badge>
                  </div>
                  <p className="mt-1 text-ink-secondary">
                    {off.designation} · {formatInr(off.annual_ctc_inr)}
                  </p>
                  <p className="mt-0.5 text-[11px] text-ink-muted">
                    Join: {off.joining_date} · Valid {off.validity_days}d
                  </p>
                </button>
              ))
            )}
          </CardContent>
        </Card>

        <Card className="min-w-0 lg:col-span-8">
          <CardHeader>
            <CardTitle>
              {selectedOffer
                ? `${selectedOffer.candidate_name} — ${selectedOffer.designation}`
                : "Offer Details & Approval Gate"}
            </CardTitle>
            <CardDescription>
              {selectedOffer
                ? `${selectedOffer.job_title} · ${selectedOffer.work_location}`
                : "Choose an offer from the left list to inspect breakup, PDF, and actions."}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4 text-xs">
            {!selectedOffer ? (
              <p className="text-ink-muted">No offer selected.</p>
            ) : (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-canvas p-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant={offerStatusVariant(selectedOffer.status)}>
                        Status: {selectedOffer.status}
                      </Badge>
                      <Badge variant="neutral">
                        PDF Mode: {selectedOffer.pdf_render_mode || "mock"}
                      </Badge>
                      <Badge variant="primary">
                        {formatInr(selectedOffer.annual_ctc_inr)} / yr
                      </Badge>
                    </div>
                    <p className="text-ink-secondary">
                      Expires:{" "}
                      {selectedOffer.expires_at
                        ? new Date(selectedOffer.expires_at).toLocaleString()
                        : `${selectedOffer.validity_days} days after sending`}
                      {selectedOffer.accepted_ip
                        ? ` · Accepted from IP ${selectedOffer.accepted_ip}`
                        : ""}
                    </p>
                    {selectedOffer.decline_reason && (
                      <p className="text-danger">
                        <strong>Decline Reason:</strong> {selectedOffer.decline_reason}
                      </p>
                    )}
                  </div>

                  <div className="flex flex-wrap gap-2">
                    {canCreate && selectedOffer.status === "draft" && (
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={busy}
                        onClick={() => void handleSubmitApproval(selectedOffer)}
                      >
                        Submit for HR Approval
                      </Button>
                    )}
                    {canApprove &&
                      (selectedOffer.status === "draft" ||
                        selectedOffer.status === "pending_approval") && (
                        <>
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={busy}
                            onClick={() => void handleApproveOffer(selectedOffer, false)}
                          >
                            Approve Only
                          </Button>
                          <Button
                            size="sm"
                            disabled={busy}
                            onClick={() => void handleApproveOffer(selectedOffer, true)}
                          >
                            Approve &amp; Send Offer
                          </Button>
                        </>
                      )}
                    {canApprove && selectedOffer.status === "approved" && (
                      <Button
                        size="sm"
                        disabled={busy}
                        onClick={() => void handleSendApproved(selectedOffer)}
                      >
                        Send Approved Offer
                      </Button>
                    )}
                    {selectedOffer.has_pdf && (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => void handleDownloadPdf(selectedOffer)}
                      >
                        <i className="bi bi-file-earmark-pdf mr-1.5" aria-hidden="true" />
                        Download Offer PDF
                      </Button>
                    )}
                  </div>
                </div>

                {/* Encrypted Annual INR CTC Breakup Display */}
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                  {Object.entries(selectedOffer.ctc_breakup || {}).map(([key, val]) => (
                    <div key={key} className="rounded-md border border-border bg-surface p-2.5">
                      <p className="text-[11px] uppercase tracking-wide text-ink-muted">
                        {key.replace(/_inr$/, "").replace(/_/g, " ")}
                      </p>
                      <p className="mt-0.5 font-semibold text-ink">{formatInr(val)}</p>
                    </div>
                  ))}
                </div>

                {/* Pre-Approval Editable Fields */}
                {canUpdate &&
                  (selectedOffer.status === "draft" ||
                    selectedOffer.status === "pending_approval") && (
                    <div className="rounded-lg border border-primary-border bg-primary-pale/30 p-3 space-y-3">
                      <p className="font-semibold text-primary-deep">
                        Edit Pre-Approval Terms (Locked after HR Approval)
                      </p>
                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                        <div>
                          <Label htmlFor="edit-loc">Work Location</Label>
                          <Input
                            id="edit-loc"
                            value={editLocation}
                            onChange={(e) => {
                              editDirtyRef.current = true;
                              setEditLocation(e.target.value);
                            }}
                          />
                        </div>
                        <div>
                          <Label htmlFor="edit-joining">Joining Date</Label>
                          <Input
                            id="edit-joining"
                            type="date"
                            value={editJoiningDate}
                            onChange={(e) => {
                              editDirtyRef.current = true;
                              setEditJoiningDate(e.target.value);
                            }}
                          />
                        </div>
                        <div>
                          <Label htmlFor="edit-validity">Validity (Days)</Label>
                          <Input
                            id="edit-validity"
                            type="number"
                            min={1}
                            max={60}
                            value={editValidityDays}
                            onChange={(e) => {
                              editDirtyRef.current = true;
                              setEditValidityDays(e.target.value);
                            }}
                          />
                        </div>
                      </div>
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={busy}
                        onClick={() => void handleSaveDraftEdit()}
                      >
                        Save Draft Updates
                      </Button>
                    </div>
                  )}

                {/* Next-Best Candidate Suggestions on Declined / Expired */}
                {(selectedOffer.status === "declined" || selectedOffer.status === "expired") && (
                  <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-3 space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <p className="font-semibold text-ink">
                        Offer {selectedOffer.status} — Backup Candidate Suggestions
                      </p>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => void handleLoadNextCandidates(selectedOffer)}
                      >
                        Load Next-Best Candidates
                      </Button>
                    </div>
                    {nextCandidates.length > 0 && (
                      <div className="space-y-1.5">
                        {nextCandidates.map((cand) => (
                          <div
                            key={cand.application_id}
                            className="flex flex-wrap items-center justify-between gap-2 rounded border border-border bg-surface px-3 py-2"
                          >
                            <div>
                              <span className="font-semibold text-ink">{cand.candidate_name}</span>{" "}
                              · Score {cand.score}% · <code>{cand.status}</code>
                              <p className="text-[11px] text-ink-secondary">{cand.reason}</p>
                            </div>
                            {canCreate && (
                              <Button
                                size="sm"
                                onClick={() => {
                                  setApplicationId(cand.application_id);
                                  setDesignation(selectedOffer.designation);
                                  setComposerOpen(true);
                                }}
                              >
                                Draft Replacement Offer
                              </Button>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {/* Offer Letter Preview */}
                <div className="space-y-1.5">
                  <p className="font-semibold text-ink">Offer Letter Preview</p>
                  <OfferLetterPreview
                    companyName={user?.company?.name || "Recruitment CRM"}
                    candidateName={selectedOffer.candidate_name}
                    designation={selectedOffer.designation}
                    workLocation={selectedOffer.work_location}
                    joiningDate={selectedOffer.joining_date}
                    probationMonths={selectedOffer.probation_months}
                    validityDays={selectedOffer.validity_days}
                    annualCtcInr={selectedOffer.annual_ctc_inr}
                    ctcBreakup={selectedOffer.ctc_breakup}
                    termsAndConditions={selectedOffer.terms_and_conditions}
                  />
                </div>
              </>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
