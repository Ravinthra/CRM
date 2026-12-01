import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { BlurFade } from "@/components/magicui/blur-fade";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  ROLE_TRACK_OPTIONS,
  assignRound2AssessmentApi,
  createRoleAssessmentApi,
  createRound2ProblemApi,
  fetchCompanyApplicationsApi,
  fetchRoleAssessmentsApi,
  fetchRound2AssignmentsApi,
  fetchRound2ProblemsApi,
  fetchUsersApi,
  type ApplicationRecord,
  type AssessmentAttemptStaffRecord,
  type CodeLanguageValue,
  type CodingProblemStaffRecord,
  type RoleAssessmentRecord,
  type RoleTrackValue,
  type TaskTypeValue,
  type TenantUserRecord,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

type TabKey = "assignments" | "library" | "create";

export function Round2LibraryPage() {
  const { hasPermission } = useAuth();
  const canCreate = hasPermission("interviews.create");
  const canReadUsers = hasPermission("users_roles_settings.read");

  const [activeTab, setActiveTab] = useState<TabKey>("assignments");
  const [roleFilter, setRoleFilter] = useState<string>("");
  const [flaggedOnly, setFlaggedOnly] = useState(false);

  const [problems, setProblems] = useState<CodingProblemStaffRecord[]>([]);
  const [assessments, setAssessments] = useState<RoleAssessmentRecord[]>([]);
  const [attempts, setAttempts] = useState<AssessmentAttemptStaffRecord[]>([]);
  const [applications, setApplications] = useState<ApplicationRecord[]>([]);
  const [reviewers, setReviewers] = useState<TenantUserRecord[]>([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Assign candidate form
  const [assignAppId, setAssignAppId] = useState("");
  const [assignAsmtId, setAssignAsmtId] = useState("");
  const [assignReviewerId, setAssignReviewerId] = useState("");
  const [assignBusy, setAssignBusy] = useState(false);

  // Create Problem form
  const [probTitle, setProbTitle] = useState("");
  const [probTrack, setProbTrack] = useState<RoleTrackValue>("python");
  const [probType, setProbType] = useState<TaskTypeValue>("coding");
  const [probLang, setProbLang] = useState<CodeLanguageValue>("python");
  const [probPrompt, setProbPrompt] = useState("");
  const [probStarter, setProbStarter] = useState("def solve(data):\n    return data\n");
  const [probSampleIn, setProbSampleIn] = useState("[1, 2]");
  const [probSampleOut, setProbSampleOut] = useState("3");
  const [probHiddenIn, setProbHiddenIn] = useState("[5, 5]");
  const [probHiddenOut, setProbHiddenOut] = useState("10");
  const [probAsmtId, setProbAsmtId] = useState("");
  const [probBusy, setProbBusy] = useState(false);

  // Create Role Assessment form
  const [asmtTitle, setAsmtTitle] = useState("");
  const [asmtTrack, setAsmtTrack] = useState<RoleTrackValue>("python");
  const [asmtDuration, setAsmtDuration] = useState(60);
  const [asmtPassMark, setAsmtPassMark] = useState(60);
  const [asmtBusy, setAsmtBusy] = useState(false);

  const loadEpochRef = useRef(0);

  const loadAll = useCallback(async () => {
    const epoch = ++loadEpochRef.current;
    setLoading(true);
    setError(null);
    try {
      const [probRes, asmtRes, attRes, appRes, userRes] = await Promise.all([
        fetchRound2ProblemsApi(roleFilter ? { role_track: roleFilter } : undefined),
        fetchRoleAssessmentsApi(roleFilter || undefined),
        fetchRound2AssignmentsApi(flaggedOnly ? { plagiarism_flagged: true } : undefined),
        fetchCompanyApplicationsApi().catch(() => []),
        canReadUsers ? fetchUsersApi().catch(() => []) : Promise.resolve([]),
      ]);
      if (epoch !== loadEpochRef.current) return;
      setProblems(probRes);
      setAssessments(asmtRes);
      setAttempts(attRes);

      const eligibleApps = appRes.filter(
        (a) => !["rejected", "withdrawn", "not_qualified"].includes(a.status)
      );
      setApplications(eligibleApps);
      setAssignAppId((prev) =>
        prev && eligibleApps.some((a) => a.id === prev) ? prev : eligibleApps[0]?.id || ""
      );
      setAssignAsmtId((prev) =>
        prev && asmtRes.some((a) => a.id === prev) ? prev : asmtRes[0]?.id || ""
      );
      setProbAsmtId((prev) =>
        prev && asmtRes.some((a) => a.id === prev) ? prev : asmtRes[0]?.id || ""
      );

      const staffList = userRes.filter((u) => u.is_active);
      setReviewers(staffList);
      const preferredReviewer = staffList.find((u) => u.roles.includes("Interviewer"));
      setAssignReviewerId((prev) => prev || preferredReviewer?.id || "");
    } catch {
      if (epoch !== loadEpochRef.current) return;
      setError("Unable to load Round 2 assessments or role problem library.");
    } finally {
      if (epoch === loadEpochRef.current) setLoading(false);
    }
  }, [roleFilter, flaggedOnly, canReadUsers]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleAssign = async (e: FormEvent) => {
    e.preventDefault();
    if (!assignAppId || !assignAsmtId) {
      setError("Select both a candidate application and a Round 2 assessment blueprint.");
      return;
    }
    setAssignBusy(true);
    setError(null);
    setNotice(null);
    try {
      const created = await assignRound2AssessmentApi({
        application_id: assignAppId,
        assessment_id: assignAsmtId,
        assigned_reviewer_id: assignReviewerId || null,
      });
      setAttempts((prev) => [created, ...prev]);
      setNotice(
        `Assigned "${created.assessment_title}" to ${created.candidate_name} (${created.role_track_label}).`
      );
    } catch {
      setError("Unable to assign Round 2 assessment (ensure blueprint has at least one problem).");
    } finally {
      setAssignBusy(false);
    }
  };

  const handleCreateAssessment = async (e: FormEvent) => {
    e.preventDefault();
    if (!asmtTitle.trim()) return;
    setAsmtBusy(true);
    setError(null);
    setNotice(null);
    try {
      const matchingLibraryIds = problems
        .filter((p) => p.role_track === asmtTrack && !p.assessment_id)
        .slice(0, 4)
        .map((p) => p.id);
      const created = await createRoleAssessmentApi({
        title: asmtTitle.trim(),
        role_track: asmtTrack,
        duration_minutes: asmtDuration,
        pass_mark_percent: asmtPassMark,
        problem_ids: matchingLibraryIds,
      });
      setAssessments((prev) => [created, ...prev]);
      setAssignAsmtId(created.id);
      setProbAsmtId(created.id);
      setAsmtTitle("");
      setNotice(`Created Round 2 blueprint "${created.title}" (${created.role_track_label}).`);
    } catch {
      setError("Failed to create Round 2 role assessment blueprint.");
    } finally {
      setAsmtBusy(false);
    }
  };

  const handleCreateProblem = async (e: FormEvent) => {
    e.preventDefault();
    if (!probTitle.trim() || !probPrompt.trim()) return;
    setProbBusy(true);
    setError(null);
    setNotice(null);
    try {
      const cases =
        probType === "project"
          ? []
          : [
              {
                label: "Sample Case",
                input_data: probSampleIn,
                expected_output: probSampleOut,
                is_hidden: false,
              },
              {
                label: "Hidden Edge Case",
                input_data: probHiddenIn,
                expected_output: probHiddenOut,
                is_hidden: true,
              },
            ];
      const created = await createRound2ProblemApi({
        assessment_id: probAsmtId || null,
        role_track: probTrack,
        task_type: probType,
        language: probLang,
        title: probTitle.trim(),
        prompt: probPrompt.trim(),
        starter_code: probStarter,
        max_marks: 25,
        test_cases: cases,
      });
      setProblems((prev) => [created, ...prev]);
      setProbTitle("");
      setProbPrompt("");
      setNotice(`Added "${created.title}" (${created.task_type_label}) to problem library.`);
      await loadAll();
    } catch {
      setError("Failed to create Round 2 problem and test cases.");
    } finally {
      setProbBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <BlurFade delay={0.02}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-primary">
              M6 Round 2 · Monaco &amp; Isolated Judge0
            </p>
            <h1 className="text-2xl font-bold text-ink">Round 2 Coding &amp; Practical Library</h1>
            <p className="mt-1 text-sm text-ink-secondary">
              Role-based coding, debugging, real-time &amp; project tasks across 10 engineering
              tracks (Pass mark ≥ 60%, isolated sandbox execution &amp; plagiarism detection).
            </p>
          </div>
          <Badge variant="primary">Judge0 Sandbox Enforced</Badge>
        </div>
      </BlurFade>

      {error && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-danger">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-lg border border-primary-border bg-primary-pale p-3 text-xs text-primary-deep">
          {notice}
        </div>
      )}

      {/* Navigation Tabs */}
      <div role="tablist" aria-label="Round 2 Sections" className="flex flex-wrap gap-2 border-b border-border pb-3">
        {[
          { key: "assignments" as const, label: `Candidate Attempts (${attempts.length})` },
          { key: "library" as const, label: `10-Role Problem Library (${problems.length})` },
          ...(canCreate ? [{ key: "create" as const, label: "Build Blueprint & Problem" }] : []),
        ].map((tab) => (
          <Button
            key={tab.key}
            role="tab"
            aria-selected={activeTab === tab.key}
            size="sm"
            variant={activeTab === tab.key ? "default" : "outline"}
            onClick={() => setActiveTab(tab.key)}
          >
            {tab.label}
          </Button>
        ))}
      </div>

      {/* Role Track Filter Pills */}
      <div className="flex flex-wrap items-center gap-1.5">
        <Button
          size="sm"
          variant={roleFilter === "" ? "default" : "outline"}
          onClick={() => setRoleFilter("")}
        >
          All 10 Roles
        </Button>
        {ROLE_TRACK_OPTIONS.map((t) => (
          <Button
            key={t.value}
            size="sm"
            variant={roleFilter === t.value ? "default" : "outline"}
            onClick={() => setRoleFilter(t.value)}
          >
            {t.label}
          </Button>
        ))}
      </div>

      {activeTab === "assignments" && (
        <div className="space-y-6">
          {canCreate && (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Assign Candidate to Round 2</CardTitle>
                <CardDescription>
                  Invite a candidate into a role-specific Round 2 coding &amp; practical room and
                  assign an interviewer/reviewer.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form className="grid min-w-0 gap-4 sm:grid-cols-2 lg:grid-cols-4" onSubmit={(e) => void handleAssign(e)}>
                  <div className="min-w-0 space-y-1">
                    <Label htmlFor="r2-app">Candidate Application</Label>
                    <select
                      id="r2-app"
                      className="h-9 w-full min-w-0 max-w-full rounded-md border border-border bg-surface px-2.5 text-xs text-ink"
                      value={assignAppId}
                      onChange={(e) => setAssignAppId(e.target.value)}
                    >
                      {applications.length === 0 ? (
                        <option value="">No eligible applications</option>
                      ) : (
                        applications.map((a) => (
                          <option key={a.id} value={a.id}>
                            {a.candidate_name} ({a.candidate_email}) — {a.job_title} [{a.status}]
                          </option>
                        ))
                      )}
                    </select>
                  </div>
                  <div className="min-w-0 space-y-1">
                    <Label htmlFor="r2-asmt">Role Assessment Blueprint</Label>
                    <select
                      id="r2-asmt"
                      className="h-9 w-full min-w-0 max-w-full rounded-md border border-border bg-surface px-2.5 text-xs text-ink"
                      value={assignAsmtId}
                      onChange={(e) => setAssignAsmtId(e.target.value)}
                    >
                      {assessments.length === 0 ? (
                        <option value="">No blueprints found</option>
                      ) : (
                        assessments.map((asmt) => (
                          <option key={asmt.id} value={asmt.id}>
                            {asmt.title} ({asmt.role_track_label} · {asmt.problem_count} tasks)
                          </option>
                        ))
                      )}
                    </select>
                  </div>
                  <div className="min-w-0 space-y-1">
                    <Label htmlFor="r2-rev">Assigned Interviewer (Optional)</Label>
                    <select
                      id="r2-rev"
                      className="h-9 w-full min-w-0 max-w-full rounded-md border border-border bg-surface px-2.5 text-xs text-ink"
                      value={assignReviewerId}
                      onChange={(e) => setAssignReviewerId(e.target.value)}
                    >
                      <option value="">Unassigned (Recruiter / HR)</option>
                      {reviewers.map((u) => (
                        <option key={u.id} value={u.id}>
                          {u.full_name} ({u.roles.join(", ")})
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="flex items-end">
                    <Button
                      type="submit"
                      className="h-auto min-h-9 w-full whitespace-normal py-2"
                      disabled={assignBusy || !assignAppId}
                    >
                      {assignBusy ? "Assigning..." : "Assign Round 2 Assessment"}
                    </Button>
                  </div>
                </form>
              </CardContent>
            </Card>
          )}

          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle className="text-base">Round 2 Candidate Queue</CardTitle>
                  <CardDescription>
                    Test-case pass marks, integrity telemetry, and plagiarism review reports.
                  </CardDescription>
                </div>
                <Button
                  size="sm"
                  variant={flaggedOnly ? "default" : "outline"}
                  onClick={() => setFlaggedOnly((p) => !p)}
                >
                  {flaggedOnly ? "Showing Plagiarism Flagged" : "Filter Plagiarism Flagged"}
                </Button>
              </div>
            </CardHeader>
            <CardContent className="space-y-3">
              {loading ? (
                <p className="text-xs text-ink-muted">Loading Round 2 assignments...</p>
              ) : attempts.length === 0 ? (
                <p className="text-xs text-ink-muted">
                  No Round 2 assessment attempts match this filter yet.
                </p>
              ) : (
                attempts.map((att) => (
                  <div
                    key={att.id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-canvas p-3.5 text-xs"
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-bold text-ink">{att.candidate_name}</span>
                        <Badge variant={att.passed ? "success" : att.status === "failed" ? "danger" : "primary"}>
                          {att.status}
                        </Badge>
                        {att.plagiarism_flagged && (
                          <Badge variant="danger">
                            Plagiarism Flagged ({att.max_plagiarism_percent}%)
                          </Badge>
                        )}
                      </div>
                      <p className="text-ink-secondary">
                        {att.assessment_title} · Track: <strong>{att.role_track_label}</strong> ·{" "}
                        {att.job_title}
                      </p>
                      <p className="text-ink-muted">
                        Score: <strong>{att.total_score}%</strong> · Copy/Paste:{" "}
                        {att.copy_paste_count} · Tab Switches: {att.tab_switch_count}
                        {att.assigned_reviewer_name ? ` · Reviewer: ${att.assigned_reviewer_name}` : ""}
                      </p>
                    </div>
                    <Button size="sm" variant="outline" asChild>
                      <Link to={`/app/round2/${att.id}`}>View Round 2 Report</Link>
                    </Button>
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {activeTab === "library" && (
        <div className="grid gap-4 md:grid-cols-2">
          {problems.map((prob) => (
            <Card key={prob.id}>
              <CardHeader className="pb-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <CardTitle className="text-sm">{prob.title}</CardTitle>
                  <div className="flex flex-wrap gap-1.5">
                    <Badge variant="primary">{prob.role_track_label}</Badge>
                    <Badge variant="neutral">{prob.task_type_label}</Badge>
                    <Badge variant="neutral">{prob.language.toUpperCase()}</Badge>
                  </div>
                </div>
                <CardDescription>
                  Max Marks: {prob.max_marks} · Test Cases: {prob.test_cases.length}
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-2 text-xs text-ink-secondary">
                <p>{prob.prompt}</p>
                {prob.test_cases.length > 0 && (
                  <p className="text-[11px] text-ink-muted">
                    Includes {prob.test_cases.filter((tc) => !tc.is_hidden).length} visible sample &amp;{" "}
                    {prob.test_cases.filter((tc) => tc.is_hidden).length} hidden grading case(s).
                  </p>
                )}
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {activeTab === "create" && canCreate && (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">1. Create Role Assessment Blueprint</CardTitle>
              <CardDescription>
                Links library problems automatically for the chosen engineering track.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form className="space-y-3" onSubmit={(e) => void handleCreateAssessment(e)}>
                <div className="space-y-1">
                  <Label htmlFor="asmt-title">Blueprint Title</Label>
                  <Input
                    id="asmt-title"
                    required
                    value={asmtTitle}
                    onChange={(e) => setAsmtTitle(e.target.value)}
                    placeholder="Senior Python Backend Round 2"
                  />
                </div>
                <div className="grid gap-3 sm:grid-cols-3">
                  <div className="space-y-1">
                    <Label htmlFor="asmt-track">Role Track</Label>
                    <select
                      id="asmt-track"
                      className="h-9 w-full rounded-md border border-border bg-surface px-2.5 text-xs text-ink"
                      value={asmtTrack}
                      onChange={(e) => setAsmtTrack(e.target.value as RoleTrackValue)}
                    >
                      {ROLE_TRACK_OPTIONS.map((t) => (
                        <option key={t.value} value={t.value}>
                          {t.label}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="asmt-dur">Duration (min)</Label>
                    <Input
                      id="asmt-dur"
                      type="number"
                      min={15}
                      max={240}
                      value={asmtDuration}
                      onChange={(e) => setAsmtDuration(Number(e.target.value))}
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="asmt-pass">Pass %</Label>
                    <Input
                      id="asmt-pass"
                      type="number"
                      min={1}
                      max={100}
                      value={asmtPassMark}
                      onChange={(e) => setAsmtPassMark(Number(e.target.value))}
                    />
                  </div>
                </div>
                <Button type="submit" disabled={asmtBusy}>
                  {asmtBusy ? "Creating..." : "Create Role Blueprint"}
                </Button>
              </form>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">2. Add Coding / Debug / Project Task</CardTitle>
              <CardDescription>
                Supports coding test cases, debugging, real-time tasks, and project prompts.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form className="space-y-3" onSubmit={(e) => void handleCreateProblem(e)}>
                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="space-y-1">
                    <Label htmlFor="prob-title">Problem Title</Label>
                    <Input
                      id="prob-title"
                      required
                      value={probTitle}
                      onChange={(e) => setProbTitle(e.target.value)}
                      placeholder="Fix Cache Race Bug"
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="prob-asmt">Attach to Blueprint</Label>
                    <select
                      id="prob-asmt"
                      className="h-9 w-full rounded-md border border-border bg-surface px-2.5 text-xs text-ink"
                      value={probAsmtId}
                      onChange={(e) => setProbAsmtId(e.target.value)}
                    >
                      <option value="">Standalone Role Library</option>
                      {assessments.map((a) => (
                        <option key={a.id} value={a.id}>
                          {a.title}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
                <div className="grid gap-3 sm:grid-cols-3">
                  <div className="space-y-1">
                    <Label htmlFor="prob-track">Track</Label>
                    <select
                      id="prob-track"
                      className="h-9 w-full rounded-md border border-border bg-surface px-2.5 text-xs text-ink"
                      value={probTrack}
                      onChange={(e) => setProbTrack(e.target.value as RoleTrackValue)}
                    >
                      {ROLE_TRACK_OPTIONS.map((t) => (
                        <option key={t.value} value={t.value}>
                          {t.label}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="prob-type">Task Format</Label>
                    <select
                      id="prob-type"
                      className="h-9 w-full rounded-md border border-border bg-surface px-2.5 text-xs text-ink"
                      value={probType}
                      onChange={(e) => setProbType(e.target.value as TaskTypeValue)}
                    >
                      <option value="coding">Coding</option>
                      <option value="debugging">Debugging</option>
                      <option value="realtime">Real-Time Problem</option>
                      <option value="project">Small Project Task</option>
                    </select>
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="prob-lang">Language</Label>
                    <select
                      id="prob-lang"
                      className="h-9 w-full rounded-md border border-border bg-surface px-2.5 text-xs text-ink"
                      value={probLang}
                      onChange={(e) => setProbLang(e.target.value as CodeLanguageValue)}
                    >
                      <option value="python">Python 3</option>
                      <option value="javascript">JavaScript</option>
                      <option value="java">Java</option>
                      <option value="sql">SQL</option>
                    </select>
                  </div>
                </div>
                <div className="space-y-1">
                  <Label htmlFor="prob-prompt">Instructions / Prompt</Label>
                  <Textarea
                    id="prob-prompt"
                    required
                    rows={2}
                    value={probPrompt}
                    onChange={(e) => setProbPrompt(e.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="prob-starter">Starter Code</Label>
                  <Textarea
                    id="prob-starter"
                    rows={2}
                    value={probStarter}
                    onChange={(e) => setProbStarter(e.target.value)}
                    className="font-mono text-xs"
                  />
                </div>
                {probType !== "project" && (
                  <div className="grid gap-2 sm:grid-cols-2">
                    <div className="space-y-1">
                      <Label htmlFor="prob-s-in">Sample Input / Expected</Label>
                      <Input
                        id="prob-s-in"
                        value={probSampleIn}
                        onChange={(e) => setProbSampleIn(e.target.value)}
                      />
                      <Input
                        aria-label="Sample Expected Output"
                        value={probSampleOut}
                        onChange={(e) => setProbSampleOut(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="prob-h-in">Hidden Input / Expected</Label>
                      <Input
                        id="prob-h-in"
                        value={probHiddenIn}
                        onChange={(e) => setProbHiddenIn(e.target.value)}
                      />
                      <Input
                        aria-label="Hidden Expected Output"
                        value={probHiddenOut}
                        onChange={(e) => setProbHiddenOut(e.target.value)}
                      />
                    </div>
                  </div>
                )}
                <Button type="submit" disabled={probBusy}>
                  {probBusy ? "Saving..." : "Add Problem to Library"}
                </Button>
              </form>
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
