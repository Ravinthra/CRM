import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  approveJobApi,
  createJobApi,
  fetchJobsApi,
  submitJobForApprovalApi,
  updateJobStatusApi,
  type JobRecord,
  type JobRoundTypeValue,
  type JobStatusValue,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatInrCtc } from "@/lib/utils";

const STATUS_BADGE_MAP: Record<
  JobStatusValue,
  "primary" | "success" | "warning" | "danger" | "neutral"
> = {
  draft: "neutral",
  pending_approval: "warning",
  open: "success",
  on_hold: "warning",
  closed_filled: "primary",
  closed_cancelled: "danger",
};

const DEFAULT_ROUNDS: {
  round_type: JobRoundTypeValue;
  name: string;
  pass_mark: number;
  duration_minutes: number;
}[] = [
  { round_type: "screening", name: "AI Resume Screening", pass_mark: 60, duration_minutes: 0 },
  { round_type: "aptitude", name: "Proctored Aptitude Test", pass_mark: 51, duration_minutes: 45 },
  {
    round_type: "ai_round_1",
    name: "AI Technical Interview (Round 1)",
    pass_mark: 60,
    duration_minutes: 25,
  },
  {
    round_type: "round_2_practical",
    name: "Coding & Practical (Round 2)",
    pass_mark: 60,
    duration_minutes: 60,
  },
  { round_type: "hr_interview", name: "HR Interview", pass_mark: 60, duration_minutes: 30 },
];

export function JobsPage() {
  const { user, hasPermission } = useAuth();
  const canCreate = hasPermission("jobs.create");
  const canUpdate = hasPermission("jobs.update");
  const canApprove = hasPermission("jobs.approve");
  const companySlug = user?.company?.slug || "";

  const [jobs, setJobs] = useState<JobRecord[]>([]);
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [showCreateForm, setShowCreateForm] = useState(false);

  // Create form state
  const [title, setTitle] = useState("");
  const [department, setDepartment] = useState("Engineering");
  const [location, setLocation] = useState("Bengaluru, India");
  const [openingsCount, setOpeningsCount] = useState("1");
  const [minExp, setMinExp] = useState("2");
  const [maxExp, setMaxExp] = useState("6");
  const [qualification, setQualification] = useState("B.Tech / B.E. / MCA");
  const [salaryMinInr, setSalaryMinInr] = useState("1200000");
  const [salaryMaxInr, setSalaryMaxInr] = useState("2000000");
  const [skillsCsv, setSkillsCsv] = useState("Python, Django, PostgreSQL, React");
  const [description, setDescription] = useState("");
  const [cutoffScore, setCutoffScore] = useState("60");
  const [isAgencyJob, setIsAgencyJob] = useState(false);
  const [blindScreening, setBlindScreening] = useState(false);
  const [publishCareer, setPublishCareer] = useState(true);
  const [publishFeeds, setPublishFeeds] = useState(true);
  const [publishWhatsapp, setPublishWhatsapp] = useState(false);
  const [rounds, setRounds] = useState(DEFAULT_ROUNDS);
  const [submitting, setSubmitting] = useState(false);
  const [busyJobId, setBusyJobId] = useState<string | null>(null);
  const listEpochRef = useRef(0);

  const loadJobs = useCallback(async () => {
    const reqEpoch = ++listEpochRef.current;
    setLoading(true);
    setError(null);
    try {
      const data = await fetchJobsApi(statusFilter || undefined);
      if (listEpochRef.current === reqEpoch) {
        setJobs(data);
      }
    } catch {
      if (listEpochRef.current === reqEpoch) {
        setError("Failed to fetch jobs for your workspace.");
      }
    } finally {
      if (listEpochRef.current === reqEpoch) {
        setLoading(false);
      }
    }
  }, [statusFilter]);

  useEffect(() => {
    void loadJobs();
  }, [loadJobs]);

  const handleCreateJob = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    setSuccessMsg(null);
    try {
      const parsedSkills = skillsCsv
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const created = await createJobApi({
        title: title.trim(),
        department: department.trim(),
        location: location.trim(),
        openings_count: Number(openingsCount) || 1,
        min_experience_years: Number(minExp) || 0,
        max_experience_years: Number(maxExp) || 5,
        qualification: qualification.trim(),
        salary_min_inr: Number(salaryMinInr) || 0,
        salary_max_inr: Number(salaryMaxInr) || 0,
        skills_json: parsedSkills,
        description: description.trim(),
        screening_cutoff_score: Number(cutoffScore) || 60,
        is_agency_job: isAgencyJob,
        blind_screening_enabled: blindScreening,
        publish_to_career_page: publishCareer,
        publish_to_job_feeds: publishFeeds,
        publish_to_whatsapp: publishWhatsapp,
        rounds: rounds.map((r, index) => ({
          round_number: index + 1,
          round_type: r.round_type,
          name: r.name,
          pass_mark: Number(r.pass_mark) || 0,
          duration_minutes: Number(r.duration_minutes) || 0,
          is_required: true,
        })),
      });
      listEpochRef.current += 1;
      setJobs((prev) => [created, ...prev.filter((j) => j.id !== created.id)]);
      setLoading(false);
      setTitle("");
      setDescription("");
      setShowCreateForm(false);
      setSuccessMsg(`Draft job "${created.title}" created with ${created.rounds.length} rounds.`);
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail ||
        "Unable to create job requisition. Check salary, experience, and required fields.";
      setError(typeof detail === "string" ? detail : JSON.stringify(detail));
    } finally {
      setSubmitting(false);
    }
  };

  const handleSubmitApproval = async (jobId: string) => {
    setBusyJobId(jobId);
    setError(null);
    setSuccessMsg(null);
    try {
      const updated = await submitJobForApprovalApi(jobId, "Ready for HR approval");
      setJobs((prev) => prev.map((j) => (j.id === jobId ? updated : j)));
      setSuccessMsg(`"${updated.title}" submitted for approval.`);
    } catch {
      setError("Failed to submit job for approval.");
    } finally {
      setBusyJobId(null);
    }
  };

  const handleApprovePublish = async (jobId: string) => {
    setBusyJobId(jobId);
    setError(null);
    setSuccessMsg(null);
    try {
      const updated = await approveJobApi(jobId, "Approved for publishing");
      setJobs((prev) => prev.map((j) => (j.id === jobId ? updated : j)));
      setSuccessMsg(`"${updated.title}" approved and published (Open).`);
    } catch {
      setError("Unable to approve job. Verify HR/Admin approval permission.");
    } finally {
      setBusyJobId(null);
    }
  };

  const handleTransition = async (jobId: string, target: JobStatusValue, reason: string) => {
    setBusyJobId(jobId);
    setError(null);
    setSuccessMsg(null);
    try {
      const updated = await updateJobStatusApi(jobId, target, reason);
      setJobs((prev) => prev.map((j) => (j.id === jobId ? updated : j)));
      setSuccessMsg(`"${updated.title}" moved to ${updated.status}.`);
    } catch {
      setError("Failed to transition job status.");
    } finally {
      setBusyJobId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-primary">
            M2 Jobs &amp; Requisitions
          </p>
          <h1 className="text-xl font-bold text-ink">Job Openings &amp; Approvals</h1>
          <p className="text-sm text-ink-secondary">
            Create requisitions, configure interview rounds, approve for career page, and track feeds.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {companySlug && (
            <>
              <Button variant="outline" size="sm" asChild>
                <Link to={`/careers/${companySlug}`}>
                  <i className="bi bi-globe" aria-hidden="true" />
                  Career Page
                </Link>
              </Button>
              <a
                href={`/api/v1/careers/${companySlug}/feeds/jobs.json`}
                target="_blank"
                rel="noreferrer"
                className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-surface px-3 text-xs font-medium text-ink-secondary hover:border-primary-border hover:text-primary"
              >
                <i className="bi bi-filetype-json" aria-hidden="true" />
                JSON Feed
              </a>
              <a
                href={`/api/v1/careers/${companySlug}/feeds/jobs.xml`}
                target="_blank"
                rel="noreferrer"
                className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-surface px-3 text-xs font-medium text-ink-secondary hover:border-primary-border hover:text-primary"
              >
                <i className="bi bi-filetype-xml" aria-hidden="true" />
                XML Feed
              </a>
            </>
          )}
          {canCreate && (
            <Button
              size="sm"
              onClick={() => setShowCreateForm((v) => !v)}
              aria-expanded={showCreateForm}
            >
              <i className={`bi ${showCreateForm ? "bi-x-lg" : "bi-plus-lg"}`} aria-hidden="true" />
              {showCreateForm ? "Close Form" : "Create Job"}
            </Button>
          )}
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-danger"
        >
          {error}
        </div>
      )}
      {successMsg && (
        <div
          role="status"
          className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-700"
        >
          {successMsg}
        </div>
      )}

      {canCreate && showCreateForm && (
        <Card className="border-primary-border">
          <CardHeader>
            <CardTitle>New Job Requisition</CardTitle>
            <CardDescription>
              Created in <code>draft</code> status. Annual salaries are stored in INR CTC.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={(e) => void handleCreateJob(e)} className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                <div className="space-y-1.5">
                  <Label htmlFor="job-title">Job Title</Label>
                  <Input
                    id="job-title"
                    required
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    placeholder="e.g. Senior Backend Engineer"
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="job-dept">Department</Label>
                  <Input
                    id="job-dept"
                    value={department}
                    onChange={(e) => setDepartment(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="job-location">Location</Label>
                  <Input
                    id="job-location"
                    required
                    value={location}
                    onChange={(e) => setLocation(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="job-openings">Openings Count</Label>
                  <Input
                    id="job-openings"
                    type="number"
                    min={1}
                    max={500}
                    value={openingsCount}
                    onChange={(e) => setOpeningsCount(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="job-ctc-min">Min Annual CTC (INR)</Label>
                  <Input
                    id="job-ctc-min"
                    type="number"
                    min={0}
                    value={salaryMinInr}
                    onChange={(e) => setSalaryMinInr(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="job-ctc-max">Max Annual CTC (INR)</Label>
                  <Input
                    id="job-ctc-max"
                    type="number"
                    min={0}
                    value={salaryMaxInr}
                    onChange={(e) => setSalaryMaxInr(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="job-exp-min">Min Experience (Years)</Label>
                  <Input
                    id="job-exp-min"
                    type="number"
                    min={0}
                    max={50}
                    value={minExp}
                    onChange={(e) => setMinExp(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="job-exp-max">Max Experience (Years)</Label>
                  <Input
                    id="job-exp-max"
                    type="number"
                    min={0}
                    max={50}
                    value={maxExp}
                    onChange={(e) => setMaxExp(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="job-cutoff">Screening Cutoff (%)</Label>
                  <Input
                    id="job-cutoff"
                    type="number"
                    min={0}
                    max={100}
                    value={cutoffScore}
                    onChange={(e) => setCutoffScore(e.target.value)}
                  />
                </div>
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label htmlFor="job-qual">Qualification Requirement</Label>
                  <Input
                    id="job-qual"
                    value={qualification}
                    onChange={(e) => setQualification(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="job-skills">Required Skills (comma separated)</Label>
                  <Input
                    id="job-skills"
                    value={skillsCsv}
                    onChange={(e) => setSkillsCsv(e.target.value)}
                  />
                </div>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="job-description">Job Description</Label>
                <Textarea
                  id="job-description"
                  required
                  rows={3}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Describe role expectations, core stack, and deliverables."
                />
              </div>

              <div className="flex flex-wrap gap-4 rounded-lg border border-border bg-canvas px-4 py-3 text-xs">
                <label className="flex items-center gap-2 text-ink">
                  <input
                    type="checkbox"
                    checked={publishCareer}
                    onChange={(e) => setPublishCareer(e.target.checked)}
                    className="h-4 w-4 accent-primary"
                  />
                  Publish to Career Page
                </label>
                <label className="flex items-center gap-2 text-ink">
                  <input
                    type="checkbox"
                    checked={publishFeeds}
                    onChange={(e) => setPublishFeeds(e.target.checked)}
                    className="h-4 w-4 accent-primary"
                  />
                  Publish to JSON/XML Job Feeds
                </label>
                <label className="flex items-center gap-2 text-ink">
                  <input
                    type="checkbox"
                    checked={publishWhatsapp}
                    onChange={(e) => setPublishWhatsapp(e.target.checked)}
                    className="h-4 w-4 accent-primary"
                  />
                  Enable WhatsApp Intake
                </label>
                <label className="flex items-center gap-2 text-ink">
                  <input
                    type="checkbox"
                    checked={isAgencyJob}
                    onChange={(e) => setIsAgencyJob(e.target.checked)}
                    className="h-4 w-4 accent-primary"
                  />
                  Agency Job (Client Portal Visible)
                </label>
                <label className="flex items-center gap-2 text-ink">
                  <input
                    type="checkbox"
                    checked={blindScreening}
                    onChange={(e) => setBlindScreening(e.target.checked)}
                    className="h-4 w-4 accent-primary"
                  />
                  Blind Screening Mode
                </label>
              </div>

              <div className="space-y-2 rounded-lg border border-border p-3">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold uppercase tracking-wide text-ink-secondary">
                    Hiring Rounds &amp; Pass Marks
                  </span>
                  <span className="text-[11px] text-ink-muted">{rounds.length} rounds</span>
                </div>
                <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                  {rounds.map((r, idx) => (
                    <div
                      key={`${r.round_type}-${idx}`}
                      className="rounded-md border border-border bg-canvas p-2.5 text-xs"
                    >
                      <p className="font-semibold text-ink">
                        R{idx + 1}: {r.name}
                      </p>
                      <div className="mt-2 flex items-center gap-2">
                        <label className="flex-1 text-[11px] text-ink-secondary">
                          Pass %
                          <input
                            type="number"
                            min={0}
                            max={100}
                            value={r.pass_mark}
                            onChange={(e) => {
                              const next = [...rounds];
                              next[idx] = { ...r, pass_mark: Number(e.target.value) || 0 };
                              setRounds(next);
                            }}
                            className="mt-0.5 w-full rounded border border-border bg-surface px-2 py-1 text-xs text-ink"
                          />
                        </label>
                        <label className="flex-1 text-[11px] text-ink-secondary">
                          Minutes
                          <input
                            type="number"
                            min={0}
                            max={360}
                            value={r.duration_minutes}
                            onChange={(e) => {
                              const next = [...rounds];
                              next[idx] = { ...r, duration_minutes: Number(e.target.value) || 0 };
                              setRounds(next);
                            }}
                            className="mt-0.5 w-full rounded border border-border bg-surface px-2 py-1 text-xs text-ink"
                          />
                        </label>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              <div className="flex justify-end gap-2">
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => setShowCreateForm(false)}
                >
                  Cancel
                </Button>
                <Button type="submit" disabled={submitting}>
                  {submitting ? "Creating..." : "Create Draft Job"}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      <div className="flex flex-wrap items-center gap-2">
        {(
          [
            ["", "All"],
            ["draft", "Draft"],
            ["pending_approval", "Pending Approval"],
            ["open", "Open"],
            ["on_hold", "On Hold"],
            ["closed_filled", "Closed (Filled)"],
            ["closed_cancelled", "Closed (Cancelled)"],
          ] as const
        ).map(([val, label]) => (
          <Button
            key={val || "all"}
            size="sm"
            variant={statusFilter === val ? "default" : "outline"}
            onClick={() => setStatusFilter(val)}
          >
            {label}
          </Button>
        ))}
      </div>

      {loading ? (
        <p className="text-sm text-ink-muted">Loading jobs...</p>
      ) : jobs.length === 0 ? (
        <Card>
          <CardContent className="py-10 text-center text-sm text-ink-muted">
            No jobs match the selected filter within your RBAC scope.
          </CardContent>
        </Card>
      ) : (
        <div className="grid gap-4">
          {jobs.map((job) => (
            <Card key={job.id}>
              <CardHeader className="pb-3">
                <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-start">
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Link
                        to={`/app/jobs/${job.id}`}
                        className="text-base font-bold text-primary hover:underline"
                      >
                        {job.title}
                      </Link>
                      <Badge variant={STATUS_BADGE_MAP[job.status]}>{job.status}</Badge>
                      {job.is_agency_job && <Badge variant="primary">Agency</Badge>}
                      {job.blind_screening_enabled && <Badge variant="neutral">Blind</Badge>}
                    </div>
                    <p className="text-xs text-ink-secondary">
                      {job.department || "General"} · {job.location} ·{" "}
                      {formatInrCtc(job.salary_min_inr, job.salary_max_inr)} ·{" "}
                      {job.openings_count} opening(s)
                    </p>
                  </div>

                  <div className="flex shrink-0 flex-wrap items-center gap-2">
                    {job.status === "draft" && canUpdate && (
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={busyJobId === job.id}
                        onClick={() => void handleSubmitApproval(job.id)}
                      >
                        Submit for Approval
                      </Button>
                    )}
                    {job.status === "pending_approval" && canApprove && (
                      <Button
                        size="sm"
                        disabled={busyJobId === job.id}
                        onClick={() => void handleApprovePublish(job.id)}
                      >
                        Approve &amp; Publish
                      </Button>
                    )}
                    {job.status === "open" && canUpdate && (
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={busyJobId === job.id}
                        onClick={() =>
                          void handleTransition(job.id, "on_hold", "Paused hiring temporarily")
                        }
                      >
                        Put On Hold
                      </Button>
                    )}
                    {job.status === "on_hold" && canUpdate && (
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={busyJobId === job.id}
                        onClick={() =>
                          void handleTransition(job.id, "open", "Resumed hiring pipeline")
                        }
                      >
                        Reopen Job
                      </Button>
                    )}
                    <Button size="sm" variant="outline" asChild>
                      <Link to={`/app/jobs/${job.id}`}>Manage &amp; Applications ({job.applications_count})</Link>
                    </Button>
                  </div>
                </div>
              </CardHeader>
              <CardContent className="space-y-2 pt-0 text-xs text-ink-secondary">
                <div className="flex flex-wrap gap-1.5">
                  {job.skills_json.map((skill) => (
                    <span
                      key={skill}
                      className="rounded border border-primary-border bg-primary-pale/60 px-2 py-0.5 text-[11px] font-medium text-primary-deep"
                    >
                      {skill}
                    </span>
                  ))}
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-2 text-[11px] text-ink-muted">
                  <span>
                    Slug: <code>{job.slug}</code> · Created by {job.created_by_email}
                  </span>
                  {job.status === "open" && job.publish_to_career_page && companySlug && (
                    <Link
                      to={`/careers/${companySlug}/jobs/${job.slug}`}
                      className="font-medium text-primary hover:underline"
                    >
                      Open Career Link <i className="bi bi-box-arrow-up-right ml-0.5" />
                    </Link>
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
