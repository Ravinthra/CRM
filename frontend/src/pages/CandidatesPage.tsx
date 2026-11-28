import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  addCandidateToTalentPoolApi,
  fetchCandidatesFilteredApi,
  removeCandidateFromTalentPoolApi,
  type CandidateListRecord,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

export function CandidatesPage() {
  const { hasPermission } = useAuth();
  const canUpdate = hasPermission("candidates.update");

  const [candidates, setCandidates] = useState<CandidateListRecord[]>([]);
  const [search, setSearch] = useState("");
  const [skillFilter, setSkillFilter] = useState("");
  const [talentPoolOnly, setTalentPoolOnly] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadCandidates = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchCandidatesFilteredApi({
        search: search.trim() || undefined,
        skill: skillFilter.trim() || undefined,
        talent_pool: talentPoolOnly || undefined,
      });
      setCandidates(data);
    } catch {
      setError("Failed to load company candidates.");
    } finally {
      setLoading(false);
    }
  }, [search, skillFilter, talentPoolOnly]);

  useEffect(() => {
    void loadCandidates();
  }, [loadCandidates]);

  const handleToggleTalentPool = async (cand: CandidateListRecord) => {
    setError(null);
    setNotice(null);
    try {
      if (cand.is_talent_pool) {
        await removeCandidateFromTalentPoolApi(cand.id);
        setCandidates((prev) =>
          prev.map((c) => (c.id === cand.id ? { ...c, is_talent_pool: false } : c))
        );
        setNotice(`Removed ${cand.full_name} from Talent Pool.`);
      } else {
        await addCandidateToTalentPoolApi(cand.id, {
          category: "Warm Pipeline",
          tags_json: cand.skills.slice(0, 5),
        });
        setCandidates((prev) =>
          prev.map((c) => (c.id === cand.id ? { ...c, is_talent_pool: true } : c))
        );
        setNotice(`Added ${cand.full_name} to Talent Pool.`);
      }
    } catch {
      setError("Could not update Talent Pool membership.");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-primary">
            M3 Candidate Database &amp; Talent Pool
          </p>
          <h1 className="text-xl font-bold text-ink">Candidates &amp; Extracted Skills</h1>
          <p className="text-sm text-ink-secondary">
            Search parsed CV profiles, manage the reusable talent pool, and inspect chronological
            candidate journeys.
          </p>
        </div>

        <Button variant="outline" size="sm" asChild>
          <Link to="/app/screening">
            <i className="bi bi-cpu" aria-hidden="true" />
            AI Screening Board
          </Link>
        </Button>
      </div>

      {error && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-danger">
          {error}
        </div>
      )}
      {notice && (
        <div role="status" className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-700">
          {notice}
        </div>
      )}

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">Filter Directory</CardTitle>
          <CardDescription>
            Identities belonging to unshortlisted Blind Mode jobs remain automatically redacted.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-3 sm:flex-row sm:items-center">
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search name, email, role, location..."
            aria-label="Search candidates"
            className="sm:max-w-xs"
          />
          <Input
            value={skillFilter}
            onChange={(e) => setSkillFilter(e.target.value)}
            placeholder="Filter by skill (e.g. Django)..."
            aria-label="Filter by skill"
            className="sm:max-w-xs"
          />
          <Button
            size="sm"
            variant={talentPoolOnly ? "default" : "outline"}
            onClick={() => setTalentPoolOnly((v) => !v)}
          >
            <i className="bi bi-bookmark-star" aria-hidden="true" />
            {talentPoolOnly ? "Showing Talent Pool Only" : "Talent Pool Filter"}
          </Button>
        </CardContent>
      </Card>

      {loading ? (
        <p className="text-sm text-ink-muted">Loading candidates...</p>
      ) : candidates.length === 0 ? (
        <Card>
          <CardContent className="py-10 text-center text-sm text-ink-muted">
            No candidates match the active filters within your company scope.
          </CardContent>
        </Card>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {candidates.map((cand) => (
            <Card key={cand.id}>
              <CardHeader className="pb-2">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <Link
                        to={`/app/candidates/${cand.id}`}
                        className="text-base font-bold text-primary hover:underline"
                      >
                        {cand.full_name}
                      </Link>
                      {cand.blind_redacted && <Badge variant="warning">Blind Redacted</Badge>}
                      {cand.is_talent_pool && <Badge variant="success">Talent Pool</Badge>}
                    </div>
                    <p className="truncate text-xs text-ink-secondary">
                      {cand.email} · {cand.phone_masked || "No mobile"}
                    </p>
                  </div>
                  <Badge variant="neutral">{cand.applications_count} App(s)</Badge>
                </div>
              </CardHeader>
              <CardContent className="space-y-3 text-xs text-ink-secondary">
                <p>
                  Exp: <strong>{cand.total_experience_years} yrs</strong> ·{" "}
                  {cand.highest_qualification || "Qualification pending"} ·{" "}
                  {cand.location || "Location pending"}
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {cand.skills.length > 0 ? (
                    cand.skills.slice(0, 8).map((sk) => (
                      <span
                        key={sk}
                        className="rounded border border-primary-border bg-primary-pale/70 px-2 py-0.5 text-[11px] font-medium text-primary-deep"
                      >
                        {sk}
                      </span>
                    ))
                  ) : (
                    <span className="text-ink-muted">No parsed skills yet</span>
                  )}
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-2">
                  <Button size="sm" variant="outline" asChild>
                    <Link to={`/app/candidates/${cand.id}`}>Profile &amp; Timeline</Link>
                  </Button>
                  {canUpdate && (
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => void handleToggleTalentPool(cand)}
                    >
                      {cand.is_talent_pool ? "Remove Talent Pool" : "Add to Talent Pool"}
                    </Button>
                  )}
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
