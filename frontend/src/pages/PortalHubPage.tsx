import { Link } from "react-router-dom";

import { BlurFade } from "@/components/magicui/blur-fade";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

const PORTALS = [
  {
    title: "Staff CRM Workspace",
    description:
      "Admin, HR Manager, Recruiter, Interviewer & Management access with Password + Passkey + TOTP backup.",
    to: "/login",
    cta: "Staff Sign In",
    icon: "bi-building-check",
    badge: "Staff Passkey",
  },
  {
    title: "Client Review Portal",
    description:
      "Isolated agency client portal onboarded via 24h direct Setup Code, then Password & Passkey.",
    to: "/client/login",
    cta: "Client Sign In",
    icon: "bi-briefcase",
    badge: "Client Passkey",
  },
  {
    title: "Candidate Portal",
    description:
      "Email + Password registration & Passkey sign-in with DPDP Act 2023 consent, offers & onboarding.",
    to: "/candidate/login",
    cta: "Candidate Sign In",
    icon: "bi-person-badge",
    badge: "Candidate Passkey",
  },
];

export function PortalHubPage() {
  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="border-b border-border bg-surface">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3.5 sm:px-6">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary text-white">
              <i className="bi bi-people-fill" aria-hidden="true" />
            </span>
            <div>
              <p className="text-sm font-semibold text-ink">Hiring CRM</p>
              <p className="text-xs text-ink-muted">Multi-Tenant Recruitment &amp; Staffing</p>
            </div>
          </div>
          <Button variant="outline" size="sm" asChild>
            <Link to="/system-readiness">System Diagnostics</Link>
          </Button>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-8 px-4 py-10 sm:px-6">
        <BlurFade delay={0.04}>
          <section className="rounded-2xl border border-primary-border bg-gradient-to-br from-surface via-surface to-primary-pale/70 p-6 sm:p-8 shadow-card">
            <Badge variant="primary" className="mb-3">
              Zero-OTP Auth · Passkey &amp; Setup Code Architecture
            </Badge>
            <h1 className="text-2xl font-bold tracking-tight text-ink sm:text-3xl">
              Select Your Recruitment Portal
            </h1>
            <p className="mt-2 max-w-3xl text-sm leading-relaxed text-ink-secondary">
              Strict portal and tenant isolation across Staff, Agency Clients, and Candidates using
              Passkeys (WebAuthn), TOTP backup, and direct 24-hour setup codes.
            </p>
          </section>
        </BlurFade>

        <section className="grid grid-cols-1 gap-4 md:grid-cols-3">
          {PORTALS.map((portal, idx) => (
            <BlurFade key={portal.to} delay={0.07 + idx * 0.04}>
              <Card className="flex h-full flex-col justify-between transition hover:border-primary-border">
                <CardHeader>
                  <div className="mb-2 flex items-center justify-between">
                    <span className="flex h-10 w-10 items-center justify-center rounded-lg bg-primary-pale text-primary">
                      <i className={`bi ${portal.icon} text-lg`} aria-hidden="true" />
                    </span>
                    <Badge variant="neutral">{portal.badge}</Badge>
                  </div>
                  <CardTitle className="text-lg">{portal.title}</CardTitle>
                  <CardDescription>{portal.description}</CardDescription>
                </CardHeader>
                <CardContent className="pt-0">
                  <Button className="w-full" asChild>
                    <Link to={portal.to}>{portal.cta}</Link>
                  </Button>
                </CardContent>
              </Card>
            </BlurFade>
          ))}
        </section>
      </main>
    </div>
  );
}
