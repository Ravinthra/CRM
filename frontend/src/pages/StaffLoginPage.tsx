import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useAuth } from "@/lib/auth";

export function StaffLoginPage() {
  const { loginStaff, loginWithPasskey, loginWithTotp, completeSetupCode } = useAuth();
  const navigate = useNavigate();

  const [mode, setMode] = useState<"login" | "setup">("login");
  const [companySlug, setCompanySlug] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [setupCode, setSetupCode] = useState("");
  const [newPassword, setNewPassword] = useState("");

  const [mfaToken, setMfaToken] = useState<string | null>(null);
  const [mfaMethods, setMfaMethods] = useState<string[]>([]);
  const [totpCode, setTotpCode] = useState("");

  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handlePasswordSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const outcome = await loginStaff({
        email: email.trim(),
        password,
        company_slug: companySlug.trim() || undefined,
      });
      if (outcome.mfaRequired && outcome.mfaToken) {
        setMfaToken(outcome.mfaToken);
        setMfaMethods(outcome.mfaMethods || []);
      } else {
        navigate("/app", { replace: true });
      }
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Invalid credentials or unauthorized portal.";
      setError(typeof detail === "string" ? detail : "Staff sign-in failed.");
    } finally {
      setSubmitting(false);
    }
  };

  const handlePasskeySignIn = async () => {
    setError(null);
    if (!mfaToken && !email.trim()) {
      setError("Enter your Staff Email first to sign in with your Passkey.");
      return;
    }
    setSubmitting(true);
    try {
      await loginWithPasskey({
        mfa_token: mfaToken || undefined,
        email: mfaToken ? undefined : email.trim(),
        company_slug: mfaToken ? undefined : companySlug.trim() || undefined,
        portal_scope: "staff",
      });
      navigate("/app", { replace: true });
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        (err instanceof Error ? err.message : "Passkey authentication failed.");
      setError(typeof detail === "string" ? detail : "Passkey authentication failed.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleTotpVerify = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await loginWithTotp({
        mfa_token: mfaToken || undefined,
        email: mfaToken ? undefined : email.trim(),
        company_slug: mfaToken ? undefined : companySlug.trim() || undefined,
        portal_scope: "staff",
        code: totpCode.trim(),
      });
      navigate("/app", { replace: true });
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Invalid 6-digit authenticator code.";
      setError(typeof detail === "string" ? detail : "Authenticator verification failed.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleSetupRedeem = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await completeSetupCode({
        company_slug: companySlug.trim() || undefined,
        email: email.trim(),
        portal_scope: "staff",
        setup_code: setupCode.trim().toUpperCase(),
        new_password: newPassword,
      });
      navigate("/app", { replace: true });
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Invalid, used, or expired 24-hour setup code.";
      setError(typeof detail === "string" ? detail : "Setup code redemption failed.");
    } finally {
      setSubmitting(false);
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
          <Badge variant="primary">Staff CRM · Password &amp; Passkey</Badge>
        </div>

        <Card className="shadow-card">
          <CardHeader>
            <CardTitle className="text-xl">Sign in to Staff Workspace</CardTitle>
            <CardDescription>
              Admin, HR Manager, Recruiter, Interviewer &amp; Management workspace.
            </CardDescription>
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
                Password / Passkey
              </Button>
              <Button
                type="button"
                size="sm"
                variant={mode === "setup" ? "default" : "outline"}
                className="flex-1"
                onClick={() => {
                  setMode("setup");
                  setMfaToken(null);
                  setError(null);
                }}
              >
                Setup Code (24h) / Reset
              </Button>
            </div>
          </CardHeader>
          <CardContent>
            {error && (
              <div
                role="alert"
                className="mb-3 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-danger"
              >
                {error}
              </div>
            )}

            {mode === "setup" ? (
              <form onSubmit={(e) => void handleSetupRedeem(e)} className="space-y-3.5">
                <div className="rounded-md border border-primary-border bg-primary-pale/40 p-2.5 text-xs text-primary-deep">
                  Enter the direct 24-hour setup code provided by your Admin (never sent via
                  email/SMS/WhatsApp) to set or reset your password.
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="setup-company-slug">Company Slug (Optional)</Label>
                  <Input
                    id="setup-company-slug"
                    placeholder="acme-staffing-synth"
                    value={companySlug}
                    onChange={(e) => setCompanySlug(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="setup-email">Staff Email</Label>
                  <Input
                    id="setup-email"
                    type="email"
                    required
                    placeholder="recruiter@acme.example.test"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="setup-code">One-Time Setup Code</Label>
                  <Input
                    id="setup-code"
                    required
                    placeholder="ABCD-EF23"
                    value={setupCode}
                    onChange={(e) => setSetupCode(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="setup-new-password">New Password (min 10 chars)</Label>
                  <Input
                    id="setup-new-password"
                    type="password"
                    required
                    minLength={10}
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                  />
                </div>
                <Button type="submit" className="w-full" disabled={submitting}>
                  {submitting ? "Activating..." : "Set Password & Enter CRM"}
                </Button>
              </form>
            ) : mfaToken ? (
              <form onSubmit={(e) => void handleTotpVerify(e)} className="space-y-4">
                <div className="rounded-lg border border-primary-border bg-primary-pale/40 p-3 text-xs text-primary-deep">
                  Second-factor verification required ({mfaMethods.join(", ") || "passkey / totp"}).
                </div>
                {mfaMethods.includes("passkey") && (
                  <Button
                    type="button"
                    className="w-full"
                    disabled={submitting}
                    onClick={() => void handlePasskeySignIn()}
                  >
                    <i className="bi bi-fingerprint mr-1.5" aria-hidden="true" />
                    Verify with Enrolled Passkey
                  </Button>
                )}
                {mfaMethods.includes("totp") && (
                  <>
                    <div className="space-y-1.5">
                      <Label htmlFor="staff-totp">Authenticator App 6-Digit Code</Label>
                      <Input
                        id="staff-totp"
                        inputMode="numeric"
                        maxLength={6}
                        required
                        placeholder="123456"
                        value={totpCode}
                        onChange={(e) => setTotpCode(e.target.value)}
                      />
                    </div>
                    <Button type="submit" variant="outline" className="w-full" disabled={submitting}>
                      Verify Authenticator Code
                    </Button>
                  </>
                )}
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="w-full"
                  onClick={() => {
                    setMfaToken(null);
                    setTotpCode("");
                  }}
                >
                  Back to Password
                </Button>
              </form>
            ) : (
              <form onSubmit={(e) => void handlePasswordSubmit(e)} className="space-y-3.5">
                <div className="space-y-1.5">
                  <Label htmlFor="company-slug">
                    Company Workspace Slug (Optional if email is unique)
                  </Label>
                  <Input
                    id="company-slug"
                    placeholder="acme-staffing-synth"
                    value={companySlug}
                    onChange={(e) => setCompanySlug(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="staff-email">Work Email</Label>
                  <Input
                    id="staff-email"
                    type="email"
                    required
                    autoComplete="email"
                    placeholder="admin@acme-staffing.example.test"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="staff-password">Password</Label>
                  <Input
                    id="staff-password"
                    type="password"
                    required
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                </div>
                <Button type="submit" className="w-full" disabled={submitting}>
                  {submitting ? "Signing In..." : "Sign In"}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  className="w-full"
                  disabled={submitting}
                  onClick={() => void handlePasskeySignIn()}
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
