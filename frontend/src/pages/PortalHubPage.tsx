import { Link } from "react-router-dom";

import { BlurFade } from "@/components/magicui/blur-fade";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

const PORTALS = [
  {
    title: "Staff CRM Workspace",
    subtitle: "Admin, HR Manager, Recruiter, Interviewer & Management",
    description:
      "JWT authentication with dynamic database-driven role permissions, tenant settings, templates, and audit logs.",
    to: "/login",
    cta: "Staff Sign In",
    icon: "bi-building-check",
    badge: "Staff JWT",
  },
  {
    title: "Client Review Portal",
    subtitle: "Agency Clients",
    description:
      "Isolated Email OTP access strictly scoped to client-owned jobs and recruiter-shared candidates.",
    to: "/client/login",
    cta: "Client OTP Login",
    icon: "bi-briefcase",
    badge: "Client OTP",
  },
  {
    title: "Candidate Portal",
    subtitle: "Applicants & Candidates",
    description:
      "Separate Email OTP portal with DPDP Act 2023 consent tracking and candidate profile controls.",
    to: "/candidate/login",
    cta: "Candidate OTP Login",
    icon: "bi-person-badge",
    badge: "Candidate OTP",
  },
];

export function PortalHubPage() {
  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="border-b border-border bg-surface">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3.5 sm:px-6">
          <div className="flex items-center gap-3">
            <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary text-white">
              <i className="bi bi-diagram-3-fill" aria-hidden="true" />
            </span>
            <div>
              <p className="text-sm font-semibold text-ink sm:text-base">
                Recruitment &amp; Staffing CRM
              </p>
              <p className="text-xs text-ink-muted">Multi-Tenant AI Hiring Platform</p>
            </div>
          </div>

          <Button variant="outline" size="sm" asChild>
            <Link to="/system-readiness">
              <i className="bi bi-activity" aria-hidden="true" />
              System Readiness
            </Link>
          </Button>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-6 px-4 py-8 sm:px-6 sm:py-12">
        <BlurFade delay={0.02}>
          <section className="rounded-xl border border-primary-border bg-surface p-6 shadow-card sm:p-8">
            <Badge variant="primary">Phase 2 · M2 Jobs &amp; Public Career Portals</Badge>
            <h1 className="mt-3 text-2xl font-bold tracking-tight text-ink sm:text-3xl">
              Select Your Recruitment Portal
            </h1>
            <p className="mt-2 max-w-2xl text-sm text-ink-secondary">
              Every organization is strictly isolated by <code>company_id</code>. Staff, Client, and
              Candidate logins run on separate security boundaries.
            </p>
            <div className="mt-4 flex flex-wrap gap-2">
              <Button variant="outline" size="sm" asChild>
                <Link to="/careers/acme-staffing-synth">
                  <i className="bi bi-globe" aria-hidden="true" />
                  Browse Acme Career Page
                </Link>
              </Button>
              <Button variant="outline" size="sm" asChild>
                <Link to="/careers/horizon-tech-synth">
                  <i className="bi bi-globe" aria-hidden="true" />
                  Browse Horizon Career Page
                </Link>
              </Button>
            </div>
          </section>
        </BlurFade>

        <section className="grid gap-5 md:grid-cols-3">
          {PORTALS.map((portal) => (
            <Card key={portal.title} className="flex flex-col justify-between">
              <CardHeader>
                <div className="mb-2 flex items-center justify-between">
                  <span className="flex h-10 w-10 items-center justify-center rounded-lg bg-primary-pale text-primary">
                    <i className={`bi ${portal.icon} text-lg`} aria-hidden="true" />
                  </span>
                  <Badge variant="neutral">{portal.badge}</Badge>
                </div>
                <CardTitle>{portal.title}</CardTitle>
                <CardDescription>{portal.subtitle}</CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <p className="text-sm text-ink-secondary">{portal.description}</p>
                <Button className="w-full" asChild>
                  <Link to={portal.to}>{portal.cta}</Link>
                </Button>
              </CardContent>
            </Card>
          ))}
        </section>
      </main>
    </div>
  );
}
