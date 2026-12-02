import { useCallback, useEffect, useState, type FormEvent } from "react";

import { SecurityEnrollmentCard } from "@/components/SecurityEnrollmentCard";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  fetchCompanyDetailApi,
  updateCompanyDetailApi,
  type CompanyDetail,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

export function SettingsPage() {
  const { hasPermission } = useAuth();
  const canEdit = hasPermission("users_roles_settings.update");

  const [company, setCompany] = useState<CompanyDetail | null>(null);
  const [name, setName] = useState("");
  const [retentionDays, setRetentionDays] = useState(90);
  const [offerValidityDays, setOfferValidityDays] = useState(7);
  const [blindDefault, setBlindDefault] = useState(false);
  const [strikeAction, setStrikeAction] = useState<"freeze" | "terminate">("freeze");
  const [weights, setWeights] = useState({
    skills: 40,
    experience: 25,
    projects: 15,
    qualification: 10,
    other_requirements: 10,
  });

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  const loadSettings = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchCompanyDetailApi();
      setCompany(data);
      setName(data.name);
      setRetentionDays(data.settings.recording_retention_days);
      setOfferValidityDays(data.settings.offer_validity_days);
      setBlindDefault(data.settings.blind_screening_default);
      setStrikeAction(data.settings.proctoring_strike_action);
      setWeights(data.settings.screening_weights_json);
    } catch {
      setError("Unable to load company settings.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadSettings();
  }, [loadSettings]);

  const weightTotal = Object.values(weights).reduce((acc, v) => acc + Number(v || 0), 0);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!canEdit) return;
    setError(null);
    setSavedMsg(null);
    if (weightTotal !== 100) {
      setError(`Screening weights must sum to 100% (currently ${weightTotal}%).`);
      return;
    }
    setSaving(true);
    try {
      const updated = await updateCompanyDetailApi({
        name: name.trim(),
        settings: {
          recording_retention_days: retentionDays,
          offer_validity_days: offerValidityDays,
          blind_screening_default: blindDefault,
          proctoring_strike_action: strikeAction,
          screening_weights_json: weights,
        },
      });
      setCompany(updated);
      setSavedMsg("Company settings and rule defaults saved.");
    } catch {
      setError("Failed to save settings.");
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <Card>
        <CardContent className="p-6 text-sm text-ink-muted">Loading settings...</CardContent>
      </Card>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-ink">Company Setup, Rules &amp; Subscription</h1>
        <p className="text-sm text-ink-secondary">
          Configure brief defaults (screening weights, blind mode, 3-strike policy, retention,
          and offer validity).
        </p>
      </div>

      {error && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-danger">
          {error}
        </div>
      )}
      {savedMsg && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-700">
          {savedMsg}
        </div>
      )}

      <SecurityEnrollmentCard
        title="My Staff Passkey & Authenticator Backup"
        description="Register device passkeys and setup Authenticator App (TOTP) backup for your Staff CRM login."
      />

      {company && (
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <CardTitle>Subscription &amp; Microsoft Marketplace</CardTitle>
                <CardDescription>
                  Workspace slug: <code>{company.slug}</code> · Type: {company.company_type}
                </CardDescription>
              </div>
              <div className="flex gap-2">
                <Badge variant="primary">Plan: {company.subscription_plan.toUpperCase()}</Badge>
                <Badge variant="success">Status: {company.subscription_status.toUpperCase()}</Badge>
              </div>
            </div>
          </CardHeader>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Tenant Defaults &amp; Compliance Policy</CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={(e) => void handleSubmit(e)} className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1 sm:col-span-2">
              <Label htmlFor="company-name">Company Name</Label>
              <Input
                id="company-name"
                disabled={!canEdit}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </div>

            <div className="space-y-1">
              <Label htmlFor="retention-days">Recording Retention (Days · Default 90)</Label>
              <Input
                id="retention-days"
                type="number"
                min={1}
                max={3650}
                disabled={!canEdit}
                value={retentionDays}
                onChange={(e) => setRetentionDays(Number(e.target.value))}
              />
            </div>

            <div className="space-y-1">
              <Label htmlFor="offer-days">Offer Validity (Days · Default 7)</Label>
              <Input
                id="offer-days"
                type="number"
                min={1}
                max={90}
                disabled={!canEdit}
                value={offerValidityDays}
                onChange={(e) => setOfferValidityDays(Number(e.target.value))}
              />
            </div>

            <div className="space-y-1">
              <Label htmlFor="strike-action">Proctoring 3rd-Strike Action</Label>
              <select
                id="strike-action"
                disabled={!canEdit}
                value={strikeAction}
                onChange={(e) => setStrikeAction(e.target.value as "freeze" | "terminate")}
                className="h-9 w-full rounded-md border border-border bg-surface px-3 text-sm text-ink"
              >
                <option value="freeze">Freeze test &amp; send to recruiter review (Default)</option>
                <option value="terminate">Terminate test immediately</option>
              </select>
            </div>

            <div className="flex items-center gap-2 pt-6">
              <input
                id="blind-default"
                type="checkbox"
                disabled={!canEdit}
                checked={blindDefault}
                onChange={(e) => setBlindDefault(e.target.checked)}
                className="h-4 w-4 accent-primary"
              />
              <Label htmlFor="blind-default">Enable Blind Screening by Default</Label>
            </div>

            <div className="space-y-2 rounded-lg border border-border bg-canvas p-4 sm:col-span-2">
              <div className="flex items-center justify-between">
                <p className="text-xs font-semibold uppercase tracking-wide text-ink-secondary">
                  AI Resume Screening Weights (Must Sum to 100%)
                </p>
                <Badge variant={weightTotal === 100 ? "success" : "danger"}>
                  Total: {weightTotal}%
                </Badge>
              </div>
              <div className="grid gap-3 sm:grid-cols-5">
                {Object.entries(weights).map(([key, val]) => (
                  <div key={key} className="space-y-1">
                    <Label htmlFor={`w-${key}`} className="capitalize">
                      {key.replace("_", " ")}
                    </Label>
                    <Input
                      id={`w-${key}`}
                      type="number"
                      min={0}
                      max={100}
                      disabled={!canEdit}
                      value={val}
                      onChange={(e) =>
                        setWeights((prev) => ({ ...prev, [key]: Number(e.target.value) }))
                      }
                    />
                  </div>
                ))}
              </div>
            </div>

            {canEdit && (
              <div className="sm:col-span-2">
                <Button type="submit" disabled={saving}>
                  {saving ? "Saving..." : "Save Company Settings"}
                </Button>
              </div>
            )}
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
