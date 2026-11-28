import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { requestCandidateOtpApi } from "@/lib/api";
import { useAuth } from "@/lib/auth";

export function CandidateLoginPage() {
  const { verifyCandidateOtp } = useAuth();
  const navigate = useNavigate();

  const [companySlug, setCompanySlug] = useState("acme-staffing-synth");
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [otp, setOtp] = useState("");
  const [consentAccepted, setConsentAccepted] = useState(false);
  const [step, setStep] = useState<"request" | "verify">("request");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const handleRequest = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const res = await requestCandidateOtpApi({
        company_slug: companySlug.trim(),
        email: email.trim(),
        full_name: fullName.trim() || undefined,
        phone: phone.trim() || undefined,
      });
      setMessage(res.detail);
      setStep("verify");
    } catch {
      setError("Failed to request verification code.");
    } finally {
      setBusy(false);
    }
  };

  const handleVerify = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await verifyCandidateOtp({
        company_slug: companySlug.trim(),
        email: email.trim(),
        otp: otp.trim(),
        consent_accepted: consentAccepted,
      });
      navigate("/candidate");
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Invalid or expired OTP.";
      setError(detail);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-canvas px-4 py-8">
      <div className="w-full max-w-md space-y-4">
        <div className="flex items-center justify-between">
          <Link to="/" className="text-xs font-medium text-primary hover:underline">
            <i className="bi bi-arrow-left mr-1" aria-hidden="true" />
            All Portals
          </Link>
          <Badge variant="primary">Candidate Portal · Email OTP</Badge>
        </div>

        <Card>
          <CardHeader>
            <CardTitle>Candidate Portal Login</CardTitle>
            <CardDescription>
              Isolated candidate access with DPDP Act 2023 personal data consent.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {error && (
              <div
                role="alert"
                className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-danger"
              >
                {error}
              </div>
            )}
            {message && (
              <div className="rounded-md border border-primary-border bg-primary-pale px-3 py-2 text-xs text-primary-deep">
                {message}
              </div>
            )}

            {step === "request" ? (
              <form onSubmit={(e) => void handleRequest(e)} className="space-y-3.5">
                <div className="space-y-1">
                  <Label htmlFor="cand-company">Hiring Company Slug</Label>
                  <Input
                    id="cand-company"
                    required
                    value={companySlug}
                    onChange={(e) => setCompanySlug(e.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="cand-email">Candidate Email</Label>
                  <Input
                    id="cand-email"
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="candidate@acme.example.test"
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="cand-name">Full Name (for new candidates)</Label>
                  <Input
                    id="cand-name"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="Priya Synth"
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="cand-phone">Indian Mobile (+91)</Label>
                  <Input
                    id="cand-phone"
                    value={phone}
                    onChange={(e) => setPhone(e.target.value)}
                    placeholder="+919000012345"
                  />
                </div>
                <Button type="submit" className="w-full" disabled={busy}>
                  {busy ? "Sending Code..." : "Send 6-Digit OTP"}
                </Button>
              </form>
            ) : (
              <form onSubmit={(e) => void handleVerify(e)} className="space-y-4">
                <div className="space-y-1.5">
                  <Label htmlFor="cand-otp">6-Digit Email Verification Code</Label>
                  <Input
                    id="cand-otp"
                    required
                    maxLength={6}
                    pattern="\d{6}"
                    value={otp}
                    onChange={(e) => setOtp(e.target.value)}
                    placeholder="123456"
                  />
                </div>
                <label className="flex items-start gap-2 rounded-md border border-border bg-canvas p-3 text-xs text-ink-secondary">
                  <input
                    type="checkbox"
                    checked={consentAccepted}
                    onChange={(e) => setConsentAccepted(e.target.checked)}
                    className="mt-0.5 h-4 w-4 accent-primary"
                  />
                  <span>
                    I consent to recruitment data processing by this company under the India DPDP
                    Act 2023.
                  </span>
                </label>
                <div className="flex gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    className="flex-1"
                    onClick={() => setStep("request")}
                  >
                    Back
                  </Button>
                  <Button type="submit" className="flex-1" disabled={busy}>
                    {busy ? "Verifying..." : "Verify & Continue"}
                  </Button>
                </div>
              </form>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
