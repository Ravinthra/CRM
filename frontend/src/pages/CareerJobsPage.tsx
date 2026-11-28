import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { ChatbotWidget } from "@/components/ChatbotWidget";
import { BlurFade } from "@/components/magicui/blur-fade";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { fetchPublicCareerJobsApi, type PublicJobRecord } from "@/lib/api";
import { formatInrCtc } from "@/lib/utils";

export function CareerJobsPage() {
  const { companySlug = "" } = useParams();
  const [jobs, setJobs] = useState<PublicJobRecord[]>([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!companySlug) return;
    setLoading(true);
    setError(null);
    void fetchPublicCareerJobsApi(companySlug)
      .then(setJobs)
      .catch(() => setError("Unable to load open positions for this organization."))
      .finally(() => setLoading(false));
  }, [companySlug]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return jobs;
    return jobs.filter(
      (j) =>
        j.title.toLowerCase().includes(q) ||
        j.location.toLowerCase().includes(q) ||
        j.department.toLowerCase().includes(q) ||
        j.skills_json.some((s) => s.toLowerCase().includes(q))
    );
  }, [jobs, search]);

  const companyName = jobs[0]?.company_name || companySlug;

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="border-b border-border bg-surface">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 px-4 py-3.5 sm:px-6">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary text-white">
              <i className="bi bi-briefcase-fill" aria-hidden="true" />
            </span>
            <div>
              <p className="text-sm font-semibold text-ink">{companyName} Careers</p>
              <p className="text-xs text-ink-muted">Public Job Board · Tenant <code>{companySlug}</code></p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <Button variant="outline" size="sm" asChild>
              <Link to="/candidate/login">Candidate Login</Link>
            </Button>
            <Button variant="outline" size="sm" asChild>
              <Link to="/">All Portals</Link>
            </Button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-5xl space-y-6 px-4 py-8 sm:px-6">
        <BlurFade delay={0.02}>
          <section className="rounded-xl border border-primary-border bg-surface p-6 shadow-card">
            <Badge variant="primary">Open Positions</Badge>
            <h1 className="mt-2 text-2xl font-bold text-ink">Join {companyName}</h1>
            <p className="mt-1 text-sm text-ink-secondary">
              Explore published opportunities, review interview rounds, and apply with DPDP Act 2023
              consent protection.
            </p>
            <div className="mt-4 max-w-md">
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search by job title, skill, or location..."
                aria-label="Search open jobs"
              />
            </div>
          </section>
        </BlurFade>

        {error && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-danger">
            {error}
          </div>
        )}

        {loading ? (
          <p className="text-sm text-ink-muted">Loading career openings...</p>
        ) : filtered.length === 0 ? (
          <Card>
            <CardContent className="py-10 text-center text-sm text-ink-muted">
              No matching open jobs are currently published.
            </CardContent>
          </Card>
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {filtered.map((job) => (
              <Card key={job.id} className="flex flex-col justify-between">
                <CardHeader>
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <CardTitle className="text-lg">{job.title}</CardTitle>
                      <CardDescription>
                        {job.department || "General"} · {job.location}
                      </CardDescription>
                    </div>
                    <Badge variant="success" className="shrink-0 whitespace-nowrap">
                      {job.openings_count} Open
                    </Badge>
                  </div>
                </CardHeader>
                <CardContent className="space-y-4">
                  <p className="text-xs font-semibold text-primary-deep">
                    {formatInrCtc(job.salary_min_inr, job.salary_max_inr)} ·{" "}
                    {job.min_experience_years}-{job.max_experience_years} yrs exp
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {job.skills_json.map((skill) => (
                      <span
                        key={skill}
                        className="rounded border border-primary-border bg-primary-pale px-2 py-0.5 text-[11px] font-medium text-primary-deep"
                      >
                        {skill}
                      </span>
                    ))}
                  </div>
                  <Button className="w-full" asChild>
                    <Link to={`/careers/${companySlug}/jobs/${job.slug}`}>
                      View Details &amp; Apply
                    </Link>
                  </Button>
                </CardContent>
              </Card>
            ))}
          </div>
        )}
      </main>
      {companySlug && <ChatbotWidget companySlug={companySlug} />}
    </div>
  );
}
