import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { SetupHandoffRecord } from "@/lib/api";

interface SetupHandoffCardProps {
  handoff: SetupHandoffRecord;
  recipientEmail?: string;
  onClose?: () => void;
}

/**
 * Displays a 24-hour direct handover setup code & QR for Staff/Client onboarding
 * or password reset. Brief rules strictly forbid emailing/SMS/WhatsApping codes.
 */
export function SetupHandoffCard({ handoff, recipientEmail, onClose }: SetupHandoffCardProps) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard?.writeText(handoff.setup_code);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };

  return (
    <Card className="border-primary-border bg-primary-pale/30">
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle className="flex items-center gap-2 text-base text-primary-deep">
              <i className="bi bi-qr-code" aria-hidden="true" />
              Direct 24-Hour Setup Code &amp; QR Handoff
            </CardTitle>
            <CardDescription>
              {recipientEmail ? `For ${recipientEmail} · ` : ""}
              Portal: <strong>{handoff.portal_scope}</strong> · Company:{" "}
              <code>{handoff.company_slug}</code>
            </CardDescription>
          </div>
          <div className="flex items-center gap-2">
            <Badge variant="primary">Valid {handoff.expires_in_hours}h</Badge>
            {onClose && (
              <Button type="button" variant="outline" size="sm" onClick={onClose}>
                Dismiss
              </Button>
            )}
          </div>
        </div>
      </CardHeader>
      <CardContent className="grid gap-4 sm:grid-cols-3">
        <div className="space-y-2 sm:col-span-2 text-xs">
          <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-amber-900">
            <strong>Direct Handover Only:</strong> Share this one-time code or QR directly with the
            user. Never send setup codes or passwords via email, SMS, or WhatsApp.
          </div>
          <div className="flex flex-wrap items-center gap-2 rounded-lg border border-border bg-surface p-3">
            <div>
              <p className="text-[11px] uppercase tracking-wide text-ink-muted">One-Time Setup Code</p>
              <p className="font-mono text-lg font-bold tracking-wider text-ink">
                {handoff.setup_code}
              </p>
            </div>
            <Button type="button" size="sm" variant="outline" onClick={() => void handleCopy()}>
              {copied ? "Copied" : "Copy Code"}
            </Button>
          </div>
          <p className="text-[11px] text-ink-secondary">
            Expires at: {new Date(handoff.expires_at).toLocaleString()}
          </p>
        </div>
        <div className="flex flex-col items-center justify-center rounded-lg border border-border bg-surface p-3">
          {handoff.qr_data_uri ? (
            <img
              src={handoff.qr_data_uri}
              alt="Direct Setup Code QR"
              className="h-32 w-32 rounded border border-border bg-white p-1"
            />
          ) : (
            <p className="text-xs text-ink-muted">QR unavailable</p>
          )}
          <span className="mt-1 text-[11px] text-ink-muted">Scan for Setup Handoff</span>
        </div>
      </CardContent>
    </Card>
  );
}
