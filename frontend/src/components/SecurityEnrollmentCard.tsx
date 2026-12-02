import { browserSupportsWebAuthn } from "@simplewebauthn/browser";
import { useCallback, useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  beginTotpSetupApi,
  confirmTotpSetupApi,
  deletePasskeyApi,
  fetchPasskeysApi,
  type PasskeyCredentialRecord,
  type TotpSetupResponse,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

interface SecurityEnrollmentCardProps {
  title?: string;
  description?: string;
  compact?: boolean;
}

/**
 * Shared Passkey (WebAuthn) and Authenticator App (pyotp) enrollment widget
 * reused across Staff Settings, Client Portal, Candidate Portal, and Offers.
 */
export function SecurityEnrollmentCard({
  title = "Passkey & Authenticator Security",
  description = "Manage device passkeys (biometrics / PIN) and Authenticator App TOTP backup.",
  compact = false,
}: SecurityEnrollmentCardProps) {
  const { user, registerPasskeyForCurrentUser, refreshUser } = useAuth();
  const [passkeys, setPasskeys] = useState<PasskeyCredentialRecord[]>([]);
  const [deviceLabel, setDeviceLabel] = useState("Laptop / Phone Passkey");
  const [totpSetup, setTotpSetup] = useState<TotpSetupResponse | null>(null);
  const [totpCode, setTotpCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const webAuthnSupported =
    typeof window !== "undefined" && typeof browserSupportsWebAuthn === "function"
      ? browserSupportsWebAuthn()
      : false;

  const loadPasskeys = useCallback(async () => {
    if (!user) return;
    try {
      const list = await fetchPasskeysApi();
      setPasskeys(list);
    } catch {
      // Keep quiet on lightweight views or test stubs if unmocked.
    }
  }, [user]);

  useEffect(() => {
    void loadPasskeys();
  }, [loadPasskeys]);

  if (!user) {
    return null;
  }

  const handleRegisterPasskey = async () => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const created = await registerPasskeyForCurrentUser(deviceLabel.trim() || "Device Passkey");
      setPasskeys((prev) => [created, ...prev]);
      setNotice(`Passkey "${created.device_label}" registered cleanly.`);
    } catch (err: unknown) {
      const msg =
        err instanceof Error
          ? err.message
          : "Passkey registration cancelled or failed. Ensure HTTPS or localhost.";
      setError(msg);
    } finally {
      setBusy(false);
    }
  };

  const handleDeletePasskey = async (id: string) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await deletePasskeyApi(id);
      setPasskeys((prev) => prev.filter((p) => p.id !== id));
      await refreshUser();
      setNotice("Passkey removed cleanly.");
    } catch {
      setError("Could not remove passkey.");
    } finally {
      setBusy(false);
    }
  };

  const handleBeginTotp = async () => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const setup = await beginTotpSetupApi();
      setTotpSetup(setup);
      setTotpCode("");
    } catch {
      setError("Could not initialize Authenticator App setup.");
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmTotp = async () => {
    const cleaned = totpCode.trim();
    if (!/^\d{6}$/.test(cleaned)) {
      setError("Enter the 6-digit code from your Authenticator App.");
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await confirmTotpSetupApi({ code: cleaned });
      setTotpSetup(null);
      setTotpCode("");
      await refreshUser();
      setNotice("Authenticator App (TOTP) backup enabled.");
    } catch {
      setError("Invalid 6-digit authenticator code.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card className="border-primary-border/70">
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <i className="bi bi-fingerprint text-primary" aria-hidden="true" />
              {title}
            </CardTitle>
            <CardDescription>{description}</CardDescription>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge variant={passkeys.length > 0 || (user.passkey_count || 0) > 0 ? "success" : "neutral"}>
              Passkeys: {Math.max(passkeys.length, user.passkey_count || 0)}
            </Badge>
            <Badge variant={user.totp_enabled ? "success" : "neutral"}>
              Authenticator: {user.totp_enabled ? "Enabled" : "Not Set"}
            </Badge>
          </div>
        </div>
      </CardHeader>
      <CardContent className="space-y-4 text-xs">
        {error && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-2.5 text-danger">
            {error}
          </div>
        )}
        {notice && (
          <div
            role="status"
            className="rounded-lg border border-emerald-200 bg-emerald-50 p-2.5 text-emerald-700"
          >
            {notice}
          </div>
        )}

        <div className="rounded-lg border border-border bg-canvas p-3 space-y-2.5">
          <div className="flex flex-wrap items-end justify-between gap-2">
            <div className="min-w-[200px] flex-1 space-y-1">
              <Label htmlFor="passkey-device-label">Passkey Device Label</Label>
              <Input
                id="passkey-device-label"
                value={deviceLabel}
                onChange={(e) => setDeviceLabel(e.target.value)}
                placeholder="Work Laptop / Phone Biometric"
                className="h-8 bg-surface text-xs"
              />
            </div>
            <Button
              type="button"
              size="sm"
              disabled={busy}
              onClick={() => void handleRegisterPasskey()}
            >
              <i className="bi bi-shield-plus mr-1.5" aria-hidden="true" />
              {busy ? "Waiting for Passkey..." : "Register New Passkey"}
            </Button>
          </div>
          {!webAuthnSupported && (
            <p className="text-[11px] text-warning">
              Browser WebAuthn API unavailable in current environment; HTTPS or localhost browser
              context is required for hardware/biometric passkeys.
            </p>
          )}
          {passkeys.length > 0 && (
            <ul className="space-y-1.5 pt-1">
              {passkeys.map((pk) => (
                <li
                  key={pk.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded border border-border bg-surface px-2.5 py-1.5"
                >
                  <div>
                    <p className="font-medium text-ink">{pk.device_label}</p>
                    <p className="text-[11px] text-ink-muted">
                      Added {new Date(pk.created_at).toLocaleDateString()}
                      {pk.last_used_at
                        ? ` · Last used ${new Date(pk.last_used_at).toLocaleDateString()}`
                        : ""}
                    </p>
                  </div>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={busy}
                    onClick={() => void handleDeletePasskey(pk.id)}
                  >
                    Remove
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </div>

        {!compact && (
          <div className="rounded-lg border border-border bg-canvas p-3 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="font-semibold text-ink">Authenticator App (TOTP Backup)</p>
                <p className="text-[11px] text-ink-secondary">
                  Scan QR in Google Authenticator, Microsoft Authenticator, or Authy as backup MFA.
                </p>
              </div>
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={busy}
                onClick={() => void handleBeginTotp()}
              >
                {user.totp_enabled ? "Rotate Authenticator Secret" : "Setup Authenticator App"}
              </Button>
            </div>

            {totpSetup && (
              <div className="grid gap-3 rounded-lg border border-border bg-surface p-3 sm:grid-cols-3">
                <div className="flex flex-col items-center justify-center">
                  <img
                    src={totpSetup.qr_data_uri}
                    alt="Authenticator TOTP QR Code"
                    className="h-28 w-28 rounded border border-border bg-white p-1"
                  />
                </div>
                <div className="space-y-2 sm:col-span-2">
                  <p className="text-[11px] text-ink-secondary">
                    Manual secret key:{" "}
                    <code className="rounded bg-canvas px-1.5 py-0.5 font-mono text-ink">
                      {totpSetup.manual_secret}
                    </code>
                  </p>
                  <div className="flex flex-wrap items-end gap-2">
                    <div className="space-y-1">
                      <Label htmlFor="totp-confirm-code">6-Digit Verification Code</Label>
                      <Input
                        id="totp-confirm-code"
                        inputMode="numeric"
                        maxLength={6}
                        value={totpCode}
                        onChange={(e) => setTotpCode(e.target.value)}
                        placeholder="123456"
                        className="h-8 w-36"
                      />
                    </div>
                    <Button
                      type="button"
                      size="sm"
                      disabled={busy}
                      onClick={() => void handleConfirmTotp()}
                    >
                      Verify &amp; Enable
                    </Button>
                  </div>
                </div>
              </div>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
