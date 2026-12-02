import { useEffect, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";

import { ChatbotWidget } from "@/components/ChatbotWidget";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  applyPublicCareerJobApi,
  fetchPublicCareerJobDetailApi,
  type ApplicationRecord,
  type PublicJobRecord,
} from "@/lib/api";
import { formatInrCtc } from "@/lib/utils";

export function CareerJobDetailPage() {
  const { companySlug = "", jobSlug = "" } = useParams();
  const [job, setJob] = useState<PublicJobRecord | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [portalPassword, setPortalPassword] = useState("");
  const [sourceCode, setSourceCode] = useState("career_page");
  const [referralName, setReferralName] = useState("");
  const [notes, setNotes] = useState("");
  const [cvFile, setCvFile] = useState<File | null>(null);
  const [consentAccepted, setConsentAccepted] = useState(false);

  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submittedApp, setSubmittedApp] = useState<ApplicationRecord | null>(null);

  useEffect(() => {
    if (!companySlug || !jobSlug) return;
    setLoading(true);
    setLoadError(null);
    void fetchPublicCareerJobDetailApi(companySlug, jobSlug)
      .then(setJob)
      .catch(() => setLoadError("This job opening is unavailable or closed."))
      .finally(() => setLoading(false));
  }, [companySlug, jobSlug]);

  const handleApply = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitError(null);
    if (!consentAccepted) {
      setSubmitError("DPDP data processing consent is mandatory before submitting your application.");
      return;
    }

    setSubmitting(true);
    try {
      const fd = new FormData();
      fd.append("full_name", fullName.trim());
      fd.append("email", email.trim());
      fd.append("phone", phone.trim());
      if (portalPassword.trim()) fd.append("password", portalPassword);
      fd.append("source_code", sourceCode);
      if (referralName.trim()) fd.append("referral_name", referralName.trim());
      if (notes.trim()) fd.append("notes", notes.trim());
      fd.append("consent_accepted", "true");
      if (cvFile) fd.append("cv_file", cvFile);

      const created = await applyPublicCareerJobApi(companySlug, jobSlug, fd);
      setSubmittedApp(created);
    } catch (err: unknown) {
      const resp = (err as { response?: { status?: number; data?: { detail?: unknown } } })
        ?.response;
      const detail = resp?.data?.detail;
      if (resp?.status === 409) {
        setSubmitError(
          typeof detail === "string"
            ? detail
            : "Duplicate application blocked: you have already applied to this opening."
        );
      } else {
        setSubmitError(
          typeof detail === "string"
            ? detail
            : detail
              ? JSON.stringify(detail)
              : "Unable to submit application. Verify mobile format (+91) and CV file type."
        );
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="border-b border-border bg-surface">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-4 py-3.5 sm:px-6">
          <Link
            to={`/careers/${companySlug}`}
            className="text-xs font-medium text-primary hover:underline"
          >
            <i className="bi bi-arrow-left mr-1" aria-hidden="true" />
            All {job?.company_name || companySlug} Openings
          </Link>
          <Button variant="outline" size="sm" asChild>
            <Link to="/candidate/login">Candidate Portal Login</Link>
          </Button>
        </div>
      </header>

      <main className="mx-auto max-w-5xl space-y-6 px-4 py-8 sm:px-6">
        {loading && <p className="text-sm text-ink-muted">Loading role details...</p>}
        {loadError && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-danger">
            {loadError}
          </div>
        )}

        {job && (
          <div className="grid gap-6 lg:grid-cols-5">
            <div className="space-y-4 lg:col-span-3">
              <Card>
                <CardHeader>
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant="success">Open Position</Badge>
                    <Badge variant="neutral">{job.department || "General"}</Badge>
                  </div>
                  <CardTitle className="text-2xl">{job.title}</CardTitle>
                  <CardDescription>
                    {job.company_name} · {job.location} ·{" "}
                    {formatInrCtc(job.salary_min_inr, job.salary_max_inr)}
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-4 text-sm text-ink-secondary">
                  <p className="whitespace-pre-line">{job.description}</p>
                  <div className="space-y-1.5">
                    <p className="text-xs font-semibold uppercase tracking-wide text-ink">
                      Key Skills
                    </p>
                    <div className="flex flex-wrap gap-1.5">
                      {job.skills_json.map((skill) => (
                        <Badge key={skill} variant="primary">
                          {skill}
                        </Badge>
                      ))}
                    </div>
                  </div>
                  <div className="space-y-1.5 border-t border-border pt-3">
                    <p className="text-xs font-semibold uppercase tracking-wide text-ink">
                      Selection Process ({job.rounds.length} Rounds)
                    </p>
                    <ul className="space-y-1 text-xs">
                      {job.rounds.map((r) => (
                        <li key={r.id}>
                          Round {r.round_number}: <strong>{r.name}</strong> (Pass &ge; {r.pass_mark}%)
                        </li>
                      ))}
                    </ul>
                  </div>
                </CardContent>
              </Card>
            </div>

            <div className="lg:col-span-2">
              <Card className="border-primary-border">
                <CardHeader>
                  <CardTitle>Apply for This Role</CardTitle>
                  <CardDescription>
                    Supported CV formats: PDF, DOCX, DOC (up to 10 MB).
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  {submittedApp ? (
                    <div className="space-y-3 rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-xs">
                      <p className="text-sm font-bold text-emerald-800">
                        Application Received
                      </p>
                      <p className="text-emerald-900">
                        Thank you, <strong>{submittedApp.candidate_name}</strong>. Your application
                        ID is <code>{submittedApp.id}</code>.
                      </p>
                      <p className="text-emerald-900">
                        Normalized Mobile: <strong>{submittedApp.candidate_phone_masked}</strong>
                      </p>
                      {submittedApp.duplicate_detected && (
                        <p className="rounded border border-amber-300 bg-amber-50 p-2 text-amber-900">
                          Existing profile linked: {submittedApp.duplicate_match_reason}
                        </p>
                      )}
                      <Button size="sm" asChild className="w-full">
                        <Link to="/candidate/login">Track Status in Candidate Portal</Link>
                      </Button>
                    </div>
                  ) : (
                    <form onSubmit={(e) => void handleApply(e)} className="space-y-3">
                      {submitError && (
                        <div
                          role="alert"
                          className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-danger"
                        >
                          {submitError}
                        </div>
                      )}

                      <div className="space-y-1">
                        <Label htmlFor="apply-name">Full Name</Label>
                        <Input
                          id="apply-name"
                          required
                          value={fullName}
                          onChange={(e) => setFullName(e.target.value)}
                          placeholder="Aarav Candidate"
                        />
                      </div>

                      <div className="space-y-1">
                        <Label htmlFor="apply-email">Email Address</Label>
                        <Input
                          id="apply-email"
                          type="email"
                          required
                          value={email}
                          onChange={(e) => setEmail(e.target.value)}
                          placeholder="aarav@example.test"
                        />
                      </div>

                      <div className="space-y-1">
                        <Label htmlFor="apply-phone">Indian Mobile (+91)</Label>
                        <Input
                          id="apply-phone"
                          required
                          value={phone}
                          onChange={(e) => setPhone(e.target.value)}
                          placeholder="9876543210 or +919876543210"
                        />
                      </div>

                      <div className="space-y-1">
                        <Label htmlFor="apply-password">
                          Candidate Portal Password (Optional, min 10 chars)
                        </Label>
                        <Input
                          id="apply-password"
                          type="password"
                          minLength={10}
                          value={portalPassword}
                          onChange={(e) => setPortalPassword(e.target.value)}
                          placeholder="Set password now to track status & add Passkey"
                        />
                      </div>

                      <div className="space-y-1">
                        <Label htmlFor="apply-source">Application Source</Label>
                        <select
                          id="apply-source"
                          value={sourceCode}
                          onChange={(e) => setSourceCode(e.target.value)}
                          className="h-9 w-full rounded-md border border-border bg-surface px-3 text-sm text-ink focus:border-primary focus:outline-none"
                        >
                          <option value="career_page">Company Career Page</option>
                          <option value="naukri_feed">Naukri Job Feed</option>
                          <option value="linkedin_feed">LinkedIn Job Feed</option>
                          <option value="indeed_feed">Indeed Job Feed</option>
                          <option value="referral">Employee Referral</option>
                        </select>
                      </div>

                      {sourceCode === "referral" && (
                        <div className="space-y-1">
                          <Label htmlFor="apply-referral">Referrer Name</Label>
                          <Input
                            id="apply-referral"
                            value={referralName}
                            onChange={(e) => setReferralName(e.target.value)}
                          />
                        </div>
                      )}

                      <div className="space-y-1">
                        <Label htmlFor="apply-cv">Resume / CV (.pdf, .docx, .doc)</Label>
                        <Input
                          id="apply-cv"
                          type="file"
                          accept=".pdf,.doc,.docx"
                          onChange={(e) => setCvFile(e.target.files?.[0] || null)}
                        />
                      </div>

                      <div className="space-y-1">
                        <Label htmlFor="apply-notes">Cover Note (Optional)</Label>
                        <Textarea
                          id="apply-notes"
                          rows={2}
                          value={notes}
                          onChange={(e) => setNotes(e.target.value)}
                        />
                      </div>

                      <label className="flex items-start gap-2 rounded-md border border-primary-border bg-primary-pale/40 p-2.5 text-xs text-ink">
                        <input
                          type="checkbox"
                          checked={consentAccepted}
                          onChange={(e) => setConsentAccepted(e.target.checked)}
                          className="mt-0.5 h-4 w-4 shrink-0 accent-primary"
                        />
                        <span>
                          I consent to collection and recruitment processing of my profile and CV
                          under India DPDP Act 2023.
                        </span>
                      </label>

                      <Button className="w-full" type="submit" disabled={submitting}>
                        {submitting ? "Submitting Application..." : "Submit Application"}
                      </Button>
                    </form>
                  )}
                </CardContent>
              </Card>
            </div>
          </div>
        )}
      </main>
      {companySlug && (
        <ChatbotWidget companySlug={companySlug} jobSlug={jobSlug} jobTitle={job?.title} />
      )}
    </div>
  );
}
