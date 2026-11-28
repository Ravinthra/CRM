import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  addCandidateToTalentPoolApi,
  fetchCandidateDetailApi,
  fetchCandidateTimelineApi,
  removeCandidateFromTalentPoolApi,
  updateCandidateProfileApi,
  type CandidateDetailRecord,
  type CandidateTimelineEvent,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

export function CandidateProfilePage() {
  const { candidateId = "" } = useParams();
  const { hasPermission } = useAuth();
  const canUpdate = hasPermission("candidates.update");

  const [candidate, setCandidate] = useState<CandidateDetailRecord | null>(null);
  const [timeline, setTimeline] = useState<CandidateTimelineEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Edit profile state
  const [location, setLocation] = useState("");
  const [expYears, setExpYears] = useState("0");
  const [qual, setQual] = useState("");
  const [skillsCsv, setSkillsCsv] = useState("");
  const [summary, setSummary] = useState("");
  const [savingProfile, setSavingProfile] = useState(false);

  // Talent pool form
  const [poolCategory, setPoolCategory] = useState("Backend Engineering");
  const [poolNotes, setPoolNotes] = useState("");

  const loadData = useCallback(async () => {
    if (!candidateId) return;
    setLoading(true);
    setError(null);
    try {
      const [detail, tl] = await Promise.all([
        fetchCandidateDetailApi(candidateId),
        fetchCandidateTimelineApi(candidateId),
      ]);
      setCandidate(detail);
      setTimeline(tl.events);
      setLocation(detail.location || "");
      setExpYears(String(detail.total_experience_years ?? 0));
      setQual(detail.highest_qualification || "");
      setSkillsCsv(detail.skills.map((s) => s.name).join(", "));
      setSummary(detail.summary || "");
    } catch {
      setError("Failed to load candidate profile or insufficient RBAC scope.");
    } finally {
      setLoading(false);
    }
  }, [candidateId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleSaveProfile = async (e: FormEvent) => {
    e.preventDefault();
    if (!candidate) return;
    setSavingProfile(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await updateCandidateProfileApi(candidate.id, {
        location: location.trim(),
        total_experience_years: Number(expYears) || 0,
        highest_qualification: qual.trim(),
        summary: summary.trim(),
        skills: skillsCsv
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
      });
      setCandidate(updated);
      setNotice("Candidate profile and skills updated.");
      await loadData();
    } catch {
      setError("Could not update candidate profile.");
    } finally {
      setSavingProfile(false);
    }
  };

  const handleAddPool = async (e: FormEvent) => {
    e.preventDefault();
    if (!candidate) return;
    setError(null);
    setNotice(null);
    try {
      await addCandidateToTalentPoolApi(candidate.id, {
        category: poolCategory.trim() || "General Bench",
        tags_json: candidate.skills.map((s) => s.name).slice(0, 6),
        notes: poolNotes.trim(),
      });
      setNotice("Candidate saved to Talent Pool.");
      await loadData();
    } catch {
      setError("Failed to add candidate to Talent Pool.");
    }
  };

  const handleRemovePool = async () => {
    if (!candidate) return;
    setError(null);
    try {
      await removeCandidateFromTalentPoolApi(candidate.id);
      setNotice("Removed from Talent Pool.");
      await loadData();
    } catch {
      setError("Failed to remove from Talent Pool.");
    }
  };

  if (loading) {
    return <p className="text-sm text-ink-muted">Loading candidate timeline...</p>;
  }

  if (!candidate) {
    return (
      <div className="space-y-3">
        {error && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-danger">
            {error}
          </div>
        )}
        <Button variant="outline" size="sm" asChild>
          <Link to="/app/candidates">Back to Candidates</Link>
        </Button>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <Link to="/app/candidates" className="text-xs font-medium text-primary hover:underline">
            <i className="bi bi-arrow-left mr-1" aria-hidden="true" />
            All Candidates
          </Link>
          <div className="mt-1 flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold text-ink">{candidate.full_name}</h1>
            {candidate.blind_redacted && <Badge variant="warning">Blind Screening Redacted</Badge>}
            {candidate.is_talent_pool && <Badge variant="success">Talent Pool</Badge>}
            {candidate.parsed_cv_source && (
              <Badge variant="primary">Parser: {candidate.parsed_cv_source}</Badge>
            )}
          </div>
          <p className="text-xs text-ink-secondary">
            {candidate.email} · {candidate.phone_masked || "No mobile"} · College:{" "}
            {candidate.college_name || "Not listed"}
          </p>
        </div>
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

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle className="text-base">Unified Candidate Journey Timeline</CardTitle>
            <CardDescription>
              Applications, AI resume screenings, manual overrides, DPDP consent, and audit events.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {timeline.length === 0 ? (
              <p className="text-xs text-ink-muted">No recorded timeline events yet.</p>
            ) : (
              timeline.map((ev, idx) => (
                <div
                  key={`${ev.timestamp}-${ev.event_type}-${idx}`}
                  className="rounded-lg border border-border bg-canvas p-3 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-bold text-ink">{ev.title}</span>
                    <Badge variant="neutral">{ev.event_type}</Badge>
                  </div>
                  {ev.details && <p className="mt-1 text-ink-secondary">{ev.details}</p>}
                  <p className="mt-1 text-[11px] text-ink-muted">
                    {new Date(ev.timestamp).toLocaleString()}
                  </p>
                </div>
              ))
            )}
          </CardContent>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Applications ({candidate.applications.length})</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-xs">
              {candidate.applications.map((app) => (
                <div key={app.id} className="rounded border border-border bg-canvas p-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <Link
                      to={`/app/jobs/${app.job_id}/screening`}
                      className="font-semibold text-primary hover:underline"
                    >
                      {app.job_title}
                    </Link>
                    <Badge variant="primary">{app.status}</Badge>
                  </div>
                  <p className="mt-1 text-ink-secondary">
                    Source: {app.source_code}{" "}
                    {app.screening_score !== null && `· Match: ${app.screening_score}% (${app.screening_outcome})`}
                  </p>
                </div>
              ))}
            </CardContent>
          </Card>

          {canUpdate && (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Talent Pool Curation</CardTitle>
              </CardHeader>
              <CardContent>
                <form onSubmit={(e) => void handleAddPool(e)} className="space-y-2.5 text-xs">
                  <div className="space-y-1">
                    <Label htmlFor="tp-cat">Category</Label>
                    <Input
                      id="tp-cat"
                      value={poolCategory}
                      onChange={(e) => setPoolCategory(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="tp-notes">Curator Notes</Label>
                    <Textarea
                      id="tp-notes"
                      rows={2}
                      value={poolNotes}
                      onChange={(e) => setPoolNotes(e.target.value)}
                    />
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <Button size="sm" type="submit">
                      {candidate.is_talent_pool ? "Update Talent Pool" : "Add to Talent Pool"}
                    </Button>
                    {candidate.is_talent_pool && (
                      <Button
                        size="sm"
                        type="button"
                        variant="outline"
                        onClick={() => void handleRemovePool()}
                      >
                        Remove
                      </Button>
                    )}
                  </div>
                </form>
              </CardContent>
            </Card>
          )}
        </div>
      </div>

      {canUpdate && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Edit Parsed Profile &amp; Skills</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={(e) => void handleSaveProfile(e)} className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1">
                <Label htmlFor="cand-loc">Location</Label>
                <Input
                  id="cand-loc"
                  value={location}
                  onChange={(e) => setLocation(e.target.value)}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="cand-exp">Experience (Years)</Label>
                <Input
                  id="cand-exp"
                  type="number"
                  step="0.5"
                  min={0}
                  max={50}
                  value={expYears}
                  onChange={(e) => setExpYears(e.target.value)}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="cand-qual">Highest Qualification</Label>
                <Input
                  id="cand-qual"
                  value={qual}
                  onChange={(e) => setQual(e.target.value)}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="cand-skills">Skills (comma separated)</Label>
                <Input
                  id="cand-skills"
                  value={skillsCsv}
                  onChange={(e) => setSkillsCsv(e.target.value)}
                />
              </div>
              <div className="space-y-1 sm:col-span-2">
                <Label htmlFor="cand-summary">Profile Summary</Label>
                <Textarea
                  id="cand-summary"
                  rows={2}
                  value={summary}
                  onChange={(e) => setSummary(e.target.value)}
                />
              </div>
              <div className="sm:col-span-2">
                <Button size="sm" type="submit" disabled={savingProfile}>
                  {savingProfile ? "Saving..." : "Save Profile Changes"}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
