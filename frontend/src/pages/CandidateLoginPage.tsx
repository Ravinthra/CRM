import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useAuth } from "@/lib/auth";

export function CandidateLoginPage() {
  const {
    registerCandidate,
    loginCandidate,
    loginWithPasskey,
    loginWithTotp,
    registerPasskeyForCurrentUser,
  } = useAuth();
  const navigate = useNavigate();

  const [mode, setMode] = useState<"login" | "register">("login");
  const [companySlug, setCompanySlug] = useState("acme-staffing-synth");
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [consentAccepted, setConsentAccepted] = useState(true);

  const [mfaToken, setMfaToken] = useState<string | null>(null);
  const [mfaMethods, setMfaMethods] = useState<string[]>([]);
  const [totpCode, setTotpCode] = useState("");
  const [registeredReady, setRegisteredReady] = useState(false);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const handlePasswordLogin = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const outcome = await loginCandidate({
        company_slug: companySlug.trim(),
        email: email.trim(),
        password,
        consent_accepted: consentAccepted,
      });
      if (outcome.mfaRequired && outcome.mfaToken) {
        setMfaToken(outcome.mfaToken);
        setMfaMethods(outcome.mfaMethods || []);
      } else {
        navigate("/candidate", { replace: true });
      }
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Invalid candidate email or password.";
      setError(typeof detail === "string" ? detail : "Candidate sign-in failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleRegister = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!consentAccepted) {
      setError("DPDP Act 2023 data processing consent is mandatory.");
      return;
    }
    setBusy(true);
    try {
      await registerCandidate({
        company_slug: companySlug.trim(),
        email: email.trim(),
        full_name: fullName.trim(),
        phone: phone.trim(),
        password,
        consent_accepted: true,
      });
      setRegisteredReady(true);
      setNotice(
        "Candidate account created with DPDP consent. Add a Passkey now for faster sign-in and offer acceptance."
      );
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Could not register candidate account.";
      setError(typeof detail === "string" ? detail : "Registration failed.");
    } finally {
      setBusy(false);
    }
  };

  const handlePasskeyLogin = async () => {
    setError(null);
    if (!mfaToken && !email.trim()) {
      setError("Enter your Candidate Email first to authenticate with your Passkey.");
      return;
    }
    setBusy(true);
    try {
      await loginWithPasskey({
        mfa_token: mfaToken || undefined,
        email: mfaToken ? undefined : email.trim(),
        company_slug: mfaToken ? undefined : companySlug.trim(),
        portal_scope: "candidate",
        consent_accepted: consentAccepted,
      });
      navigate("/candidate", { replace: true });
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        (err instanceof Error ? err.message : "Passkey sign-in failed.");
      setError(typeof detail === "string" ? detail : "Passkey sign-in failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleEnrollPasskeyAfterRegister = async () => {
    setError(null);
    setBusy(true);
    try {
      await registerPasskeyForCurrentUser("Candidate Primary Passkey");
      navigate("/candidate", { replace: true });
    } catch (err: unknown) {
      const msg =
        err instanceof Error
          ? err.message
          : "Passkey prompt declined. You can still enroll inside the portal.";
      setError(msg);
    } finally {
      setBusy(false);
    }
  };

  const handleTotpVerify = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await loginWithTotp({
        mfa_token: mfaToken || undefined,
        portal_scope: "candidate",
        code: totpCode.trim(),
      });
      navigate("/candidate", { replace: true });
    } catch {
      setError("Invalid 6-digit authenticator code.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-canvas px-4 py-10">
      <div className="w-full max-w-md space-y-4">
        <div className="flex items-center justify-between">
          <Link to="/" className="text-xs font-medium text-primary hover:underline">
            <i className="bi bi-arrow-left mr-1" aria-hidden="true" />
            Portal Directory
          </Link>
          <Badge variant="primary">Candidate Portal · Password &amp; Passkey</Badge>
        </div>

        <Card className="shadow-card">
          <CardHeader>
            <CardTitle className="text-xl">Candidate Self-Service Portal</CardTitle>
            <CardDescription>
              Register with email &amp; password, add your Passkey, and track interviews &amp; offers.
            </CardDescription>
            {!registeredReady && (
              <div className="flex gap-2 pt-2">
                <Button
                  type="button"
                  size="sm"
                  variant={mode === "login" ? "default" : "outline"}
                  className="flex-1"
                  onClick={() => {
                    setMode("login");
                    setError(null);
                  }}
                >
                  Sign In
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant={mode === "register" ? "default" : "outline"}
                  className="flex-1"
                  onClick={() => {
                    setMode("register");
                    setMfaToken(null);
                    setError(null);
                  }}
                >
                  Register Account
                </Button>
              </div>
            )}
          </CardHeader>
          <CardContent className="space-y-4">
            {error && (
              <div
                role="alert"
                className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-danger"
              >
                {error}
              </div>
            )}
            {notice && (
              <div
                role="status"
                className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-700"
              >
                {notice}
              </div>
            )}

            {registeredReady ? (
              <div className="space-y-3">
                <Button
                  type="button"
                  className="w-full"
                  disabled={busy}
                  onClick={() => void handleEnrollPasskeyAfterRegister()}
                >
                  <i className="bi bi-fingerprint mr-1.5" aria-hidden="true" />
                  {busy ? "Waiting for Browser Passkey..." : "Add Passkey Now (Recommended)"}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  className="w-full"
                  onClick={() => navigate("/candidate", { replace: true })}
                >
                  Skip for Now &amp; Open Candidate Portal
                </Button>
              </div>
            ) : mfaToken ? (
              <form onSubmit={(e) => void handleTotpVerify(e)} className="space-y-3.5">
                <div className="rounded-md border border-primary-border bg-primary-pale/40 p-2.5 text-xs text-primary-deep">
                  Complete verification ({mfaMethods.join(", ") || "passkey / totp"}).
                </div>
                {mfaMethods.includes("passkey") && (
                  <Button
                    type="button"
                    className="w-full"
                    disabled={busy}
                    onClick={() => void handlePasskeyLogin()}
                  >
                    <i className="bi bi-fingerprint mr-1.5" aria-hidden="true" />
                    Sign In with Passkey
                  </Button>
                )}
                {mfaMethods.includes("totp") && (
                  <>
                    <div className="space-y-1.5">
                      <Label htmlFor="cand-totp">Authenticator 6-Digit Code</Label>
                      <Input
                        id="cand-totp"
                        inputMode="numeric"
                        maxLength={6}
                        required
                        value={totpCode}
                        onChange={(e) => setTotpCode(e.target.value)}
                      />
                    </div>
                    <Button type="submit" variant="outline" className="w-full" disabled={busy}>
                      Verify Code
                    </Button>
                  </>
                )}
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="w-full"
                  onClick={() => setMfaToken(null)}
                >
                  Back
                </Button>
              </form>
            ) : mode === "register" ? (
              <form onSubmit={(e) => void handleRegister(e)} className="space-y-3.5">
                <div className="space-y-1.5">
                  <Label htmlFor="reg-slug">Company Career Slug</Label>
                  <Input
                    id="reg-slug"
                    required
                    value={companySlug}
                    onChange={(e) => setCompanySlug(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="reg-name">Full Name</Label>
                  <Input
                    id="reg-name"
                    required
                    placeholder="Ananya Candidate"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="reg-email">Email</Label>
                  <Input
                    id="reg-email"
                    type="email"
                    required
                    placeholder="ananya@example.test"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="reg-phone">Indian Mobile (+91 Optional)</Label>
                  <Input
                    id="reg-phone"
                    placeholder="+919876543210"
                    value={phone}
                    onChange={(e) => setPhone(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="reg-password">Password (min 10 chars)</Label>
                  <Input
                    id="reg-password"
                    type="password"
                    required
                    minLength={10}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                </div>
                <label className="flex items-start gap-2 rounded-lg border border-border bg-surface-muted p-3 text-xs text-ink-secondary">
                  <input
                    type="checkbox"
                    checked={consentAccepted}
                    onChange={(e) => setConsentAccepted(e.target.checked)}
                    className="mt-0.5 h-4 w-4 accent-primary"
                  />
                  <span>
                    <strong>DPDP Act 2023 Consent:</strong> I consent to recruitment processing
                    under this company&apos;s privacy notice.
                  </span>
                </label>
                <Button type="submit" className="w-full" disabled={busy}>
                  {busy ? "Creating Account..." : "Register Candidate Account"}
                </Button>
              </form>
            ) : (
              <form onSubmit={(e) => void handlePasswordLogin(e)} className="space-y-3.5">
                <div className="space-y-1.5">
                  <Label htmlFor="cand-slug">Company Career Slug</Label>
                  <Input
                    id="cand-slug"
                    required
                    value={companySlug}
                    onChange={(e) => setCompanySlug(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="cand-email">Candidate Email</Label>
                  <Input
                    id="cand-email"
                    type="email"
                    required
                    placeholder="candidate@acme-staffing.example.test"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="cand-password">Password</Label>
                  <Input
                    id="cand-password"
                    type="password"
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                </div>
                <label className="flex items-start gap-2 rounded-lg border border-border bg-surface-muted p-2.5 text-xs text-ink-secondary">
                  <input
                    type="checkbox"
                    checked={consentAccepted}
                    onChange={(e) => setConsentAccepted(e.target.checked)}
                    className="mt-0.5 h-4 w-4 accent-primary"
                  />
                  <span>DPDP Act 2023 processing consent confirmed.</span>
                </label>
                <Button type="submit" className="w-full" disabled={busy}>
                  {busy ? "Signing In..." : "Sign In to Candidate Portal"}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  className="w-full"
                  disabled={busy}
                  onClick={() => void handlePasskeyLogin()}
                >
                  <i className="bi bi-fingerprint mr-1.5" aria-hidden="true" />
                  Continue with Passkey
                </Button>
              </form>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
