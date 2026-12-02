import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useAuth } from "@/lib/auth";

export function ClientLoginPage() {
  const { loginClient, loginWithPasskey, loginWithTotp, completeSetupCode } = useAuth();
  const navigate = useNavigate();

  const [mode, setMode] = useState<"login" | "setup">("login");
  const [companySlug, setCompanySlug] = useState("acme-staffing-synth");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [setupCode, setSetupCode] = useState("");
  const [newPassword, setNewPassword] = useState("");

  const [mfaToken, setMfaToken] = useState<string | null>(null);
  const [mfaMethods, setMfaMethods] = useState<string[]>([]);
  const [totpCode, setTotpCode] = useState("");

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handlePasswordLogin = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const outcome = await loginClient({
        company_slug: companySlug.trim(),
        email: email.trim(),
        password,
      });
      if (outcome.mfaRequired && outcome.mfaToken) {
        setMfaToken(outcome.mfaToken);
        setMfaMethods(outcome.mfaMethods || []);
      } else {
        navigate("/client", { replace: true });
      }
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Invalid client email or password.";
      setError(typeof detail === "string" ? detail : "Client sign-in failed.");
    } finally {
      setBusy(false);
    }
  };

  const handlePasskeyLogin = async () => {
    setError(null);
    if (!mfaToken && !email.trim()) {
      setError("Enter your Client Email before signing in with a Passkey.");
      return;
    }
    setBusy(true);
    try {
      await loginWithPasskey({
        mfa_token: mfaToken || undefined,
        email: mfaToken ? undefined : email.trim(),
        company_slug: mfaToken ? undefined : companySlug.trim(),
        portal_scope: "client",
      });
      navigate("/client", { replace: true });
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        (err instanceof Error ? err.message : "Passkey sign-in failed.");
      setError(typeof detail === "string" ? detail : "Passkey sign-in failed.");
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
        portal_scope: "client",
        code: totpCode.trim(),
      });
      navigate("/client", { replace: true });
    } catch {
      setError("Invalid 6-digit authenticator code.");
    } finally {
      setBusy(false);
    }
  };

  const handleRedeemSetupCode = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await completeSetupCode({
        company_slug: companySlug.trim(),
        email: email.trim(),
        portal_scope: "client",
        setup_code: setupCode.trim().toUpperCase(),
        new_password: newPassword,
      });
      navigate("/client", { replace: true });
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Invalid or expired 24-hour client setup code.";
      setError(typeof detail === "string" ? detail : "Client setup failed.");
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
          <Badge variant="primary">Client Portal · Setup Code &amp; Passkey</Badge>
        </div>

        <Card className="shadow-card">
          <CardHeader>
            <CardTitle className="text-xl">Agency Client Portal Sign In</CardTitle>
            <CardDescription>
              Isolated client login. Client accounts cannot access internal staff screens.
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
                Setup Code (24h)
              </Button>
            </div>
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

            {mode === "setup" ? (
              <form onSubmit={(e) => void handleRedeemSetupCode(e)} className="space-y-3.5">
                <div className="rounded-md border border-primary-border bg-primary-pale/40 p-2.5 text-xs text-primary-deep">
                  Use the 24-hour one-time setup code given directly by your recruiter to set your
                  password, then enroll your Passkey inside the Client Portal.
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="client-setup-slug">Agency Company Slug</Label>
                  <Input
                    id="client-setup-slug"
                    required
                    value={companySlug}
                    onChange={(e) => setCompanySlug(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="client-setup-email">Client Email</Label>
                  <Input
                    id="client-setup-email"
                    type="email"
                    required
                    placeholder="client@partner.example.test"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="client-setup-code">24h Setup Code</Label>
                  <Input
                    id="client-setup-code"
                    required
                    placeholder="WXYZ-5678"
                    value={setupCode}
                    onChange={(e) => setSetupCode(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="client-new-password">Create Password (min 10 chars)</Label>
                  <Input
                    id="client-new-password"
                    type="password"
                    required
                    minLength={10}
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                  />
                </div>
                <Button type="submit" className="w-full" disabled={busy}>
                  {busy ? "Setting Up..." : "Set Password & Enter Client Portal"}
                </Button>
              </form>
            ) : mfaToken ? (
              <form onSubmit={(e) => void handleTotpVerify(e)} className="space-y-3.5">
                <div className="rounded-md border border-primary-border bg-primary-pale/40 p-2.5 text-xs text-primary-deep">
                  Complete second-factor verification ({mfaMethods.join(", ") || "passkey / totp"}).
                </div>
                {mfaMethods.includes("passkey") && (
                  <Button
                    type="button"
                    className="w-full"
                    disabled={busy}
                    onClick={() => void handlePasskeyLogin()}
                  >
                    <i className="bi bi-fingerprint mr-1.5" aria-hidden="true" />
                    Verify with Passkey
                  </Button>
                )}
                {mfaMethods.includes("totp") && (
                  <>
                    <div className="space-y-1.5">
                      <Label htmlFor="client-totp">Authenticator 6-Digit Code</Label>
                      <Input
                        id="client-totp"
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
            ) : (
              <form onSubmit={(e) => void handlePasswordLogin(e)} className="space-y-3.5">
                <div className="space-y-1.5">
                  <Label htmlFor="client-slug">Agency Company Slug</Label>
                  <Input
                    id="client-slug"
                    required
                    value={companySlug}
                    onChange={(e) => setCompanySlug(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="client-email">Client Email</Label>
                  <Input
                    id="client-email"
                    type="email"
                    required
                    placeholder="client@acme-staffing.example.test"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="client-password">Password</Label>
                  <Input
                    id="client-password"
                    type="password"
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                </div>
                <Button type="submit" className="w-full" disabled={busy}>
                  {busy ? "Signing In..." : "Sign In to Client Portal"}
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
