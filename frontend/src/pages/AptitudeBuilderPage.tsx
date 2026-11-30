import { useCallback, useEffect, useState, type FormEvent } from "react";

import { BlurFade } from "@/components/magicui/blur-fade";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  createAptitudeTestApi,
  createQuestionApi,
  deleteQuestionApi,
  fetchAptitudeTestsApi,
  fetchJobApplicationsApi,
  fetchJobsApi,
  fetchQuestionsApi,
  importQuestionsApi,
  inviteCandidateAptitudeApi,
  type ApplicationRecord,
  type AptitudeTestRecord,
  type JobRecord,
  type QuestionDifficultyValue,
  type QuestionRecord,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

export function AptitudeBuilderPage() {
  const { hasPermission } = useAuth();
  const canCreate = hasPermission("aptitude.create");
  const canDelete = hasPermission("aptitude.delete");

  const [tab, setTab] = useState<"tests" | "questions">("tests");
  const [jobs, setJobs] = useState<JobRecord[]>([]);
  const [tests, setTests] = useState<AptitudeTestRecord[]>([]);
  const [questions, setQuestions] = useState<QuestionRecord[]>([]);
  const [diffFilter, setDiffFilter] = useState<string>("");

  const [selectedTestId, setSelectedTestId] = useState<string>("");
  const [jobApps, setJobApps] = useState<ApplicationRecord[]>([]);
  const [inviteAppId, setInviteAppId] = useState<string>("");

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Create Question form state
  const [topic, setTopic] = useState("Python & Backend");
  const [difficulty, setDifficulty] = useState<QuestionDifficultyValue>("medium");
  const [qText, setQText] = useState("");
  const [optA, setOptA] = useState("");
  const [optB, setOptB] = useState("");
  const [optC, setOptC] = useState("");
  const [optD, setOptD] = useState("");
  const [correctIdx, setCorrectIdx] = useState(0);
  const [marks, setMarks] = useState(1);
  const [csvImport, setCsvImport] = useState("");

  // Create Test Builder state
  const [testJobId, setTestJobId] = useState("");
  const [testTitle, setTestTitle] = useState("");
  const [durationMins, setDurationMins] = useState(20);
  const [easyCount, setEasyCount] = useState(2);
  const [mediumCount, setMediumCount] = useState(2);
  const [hardCount, setHardCount] = useState(2);
  const [validityHours, setValidityHours] = useState(72);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [jobList, testList, qList] = await Promise.all([
        fetchJobsApi(),
        fetchAptitudeTestsApi(),
        fetchQuestionsApi(diffFilter ? { difficulty: diffFilter } : undefined),
      ]);
      setJobs(jobList);
      setTests(testList);
      setQuestions(qList);
      setTestJobId((prev) => prev || jobList[0]?.id || "");
      setSelectedTestId((prev) =>
        prev && testList.some((t) => t.id === prev) ? prev : testList[0]?.id || ""
      );
    } catch {
      setError("Unable to load aptitude tests or question bank.");
    } finally {
      setLoading(false);
    }
  }, [diffFilter]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const selectedTest = tests.find((t) => t.id === selectedTestId) || null;

  useEffect(() => {
    if (!selectedTest) {
      setJobApps([]);
      return;
    }
    void fetchJobApplicationsApi(selectedTest.job_id)
      .then((apps) => {
        const eligible = apps.filter(
          (a) => !["rejected", "withdrawn", "not_qualified"].includes(a.status)
        );
        setJobApps(eligible);
        setInviteAppId(eligible[0]?.id || "");
      })
      .catch(() => setJobApps([]));
  }, [selectedTest]);

  const handleCreateQuestion = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    const options = [optA, optB, optC, optD].map((s) => s.trim()).filter(Boolean);
    if (options.length < 2) {
      setError("Enter at least 2 answer options.");
      return;
    }
    try {
      const created = await createQuestionApi({
        topic: topic.trim(),
        difficulty,
        question_text: qText.trim(),
        options_json: options,
        correct_option_index: correctIdx,
        marks: Number(marks) || 1,
      });
      setQuestions((prev) => [created, ...prev]);
      setQText("");
      setOptA("");
      setOptB("");
      setOptC("");
      setOptD("");
      setNotice("Question added to company question bank.");
    } catch {
      setError("Failed to add question (check options and correct option index).");
    }
  };

  const handleCsvImport = async (e: FormEvent) => {
    e.preventDefault();
    if (!csvImport.trim()) return;
    setError(null);
    setNotice(null);
    try {
      const added = await importQuestionsApi({ csv_text: csvImport });
      setQuestions((prev) => [...added, ...prev]);
      setCsvImport("");
      setNotice(`Imported ${added.length} MCQ item(s) into question bank.`);
    } catch {
      setError("CSV import failed. Expected header: topic,difficulty,question_text,options_pipe,correct_option_index,marks");
    }
  };

  const handleCreateTest = async (e: FormEvent) => {
    e.preventDefault();
    if (!testJobId) return;
    setError(null);
    setNotice(null);
    try {
      const created = await createAptitudeTestApi({
        job_id: testJobId,
        title: testTitle.trim(),
        duration_minutes: Number(durationMins) || 20,
        pass_mark_percent: 50.0,
        easy_count: Number(easyCount) || 0,
        medium_count: Number(mediumCount) || 0,
        hard_count: Number(hardCount) || 0,
        randomize_questions: true,
        invite_validity_hours: Number(validityHours) || 72,
      });
      setTests((prev) => [created, ...prev]);
      setSelectedTestId(created.id);
      setTestTitle("");
      setNotice(`Aptitude test "${created.title}" created.`);
    } catch {
      setError("Unable to create aptitude test (check question counts & job selection).");
    }
  };

  const handleInviteCandidate = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedTest || !inviteAppId) return;
    setError(null);
    setNotice(null);
    try {
      const att = await inviteCandidateAptitudeApi(selectedTest.id, {
        application_id: inviteAppId,
      });
      setNotice(
        `Invited ${att.candidate_name} (${att.candidate_email}) with ${att.total_questions} randomized questions.`
      );
      await loadAll();
    } catch {
      setError("Unable to invite candidate (ensure question bank has active questions).");
    }
  };

  return (
    <div className="space-y-6">
      <BlurFade delay={0.02}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-primary">
              M4 Aptitude Builder &amp; Question Bank
            </p>
            <h1 className="text-xl font-bold text-ink">Aptitude Assessments &amp; Invites</h1>
            <p className="text-sm text-ink-secondary">
              Configure randomized difficulty tests (&gt;50% pass threshold), import MCQs, and
              send time-bound proctored invitations.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button
              size="sm"
              variant={tab === "tests" ? "default" : "outline"}
              onClick={() => setTab("tests")}
            >
              Test Builder &amp; Invites ({tests.length})
            </Button>
            <Button
              size="sm"
              variant={tab === "questions" ? "default" : "outline"}
              onClick={() => setTab("questions")}
            >
              Question Bank ({questions.length})
            </Button>
          </div>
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

      {loading ? (
        <p className="text-sm text-ink-muted">Loading M4 assessments...</p>
      ) : tab === "tests" ? (
        <div className="grid gap-5 lg:grid-cols-12">
          {canCreate && (
            <Card className="lg:col-span-5">
              <CardHeader>
                <CardTitle className="text-base">Create Aptitude Test</CardTitle>
                <CardDescription>
                  Picks random easy/medium/hard MCQs per candidate; strict pass &gt; 50%.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form onSubmit={(e) => void handleCreateTest(e)} className="space-y-3 text-xs">
                  <div className="space-y-1">
                    <Label htmlFor="test-job">Job Requisition</Label>
                    <select
                      id="test-job"
                      value={testJobId}
                      onChange={(e) => setTestJobId(e.target.value)}
                      className="h-9 w-full rounded-md border border-border bg-surface px-2.5 text-xs text-ink"
                    >
                      {jobs.map((j) => (
                        <option key={j.id} value={j.id}>
                          {j.title} ({j.status})
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="test-title">Assessment Title</Label>
                    <Input
                      id="test-title"
                      required
                      value={testTitle}
                      onChange={(e) => setTestTitle(e.target.value)}
                      placeholder="Backend Aptitude Screen"
                    />
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <div className="space-y-1">
                      <Label htmlFor="test-dur">Duration (min)</Label>
                      <Input
                        id="test-dur"
                        type="number"
                        min={1}
                        value={durationMins}
                        onChange={(e) => setDurationMins(Number(e.target.value))}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="test-valid">Invite Expiry (hrs)</Label>
                      <Input
                        id="test-valid"
                        type="number"
                        min={1}
                        value={validityHours}
                        onChange={(e) => setValidityHours(Number(e.target.value))}
                      />
                    </div>
                  </div>
                  <div className="grid grid-cols-3 gap-2">
                    <div className="space-y-1">
                      <Label htmlFor="cnt-easy">Easy Qs</Label>
                      <Input
                        id="cnt-easy"
                        type="number"
                        min={0}
                        value={easyCount}
                        onChange={(e) => setEasyCount(Number(e.target.value))}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="cnt-med">Medium Qs</Label>
                      <Input
                        id="cnt-med"
                        type="number"
                        min={0}
                        value={mediumCount}
                        onChange={(e) => setMediumCount(Number(e.target.value))}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="cnt-hard">Hard Qs</Label>
                      <Input
                        id="cnt-hard"
                        type="number"
                        min={0}
                        value={hardCount}
                        onChange={(e) => setHardCount(Number(e.target.value))}
                      />
                    </div>
                  </div>
                  <Button type="submit" size="sm" className="w-full">
                    Create Aptitude Test
                  </Button>
                </form>
              </CardContent>
            </Card>
          )}

          <Card className={canCreate ? "lg:col-span-7" : "lg:col-span-12"}>
            <CardHeader>
              <CardTitle className="text-base">Configured Tests &amp; Candidate Invites</CardTitle>
              <CardDescription>
                Select a test below and invite shortlisted candidates.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-2">
                {tests.map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setSelectedTestId(t.id)}
                    className={`w-full rounded-lg border p-3 text-left text-xs transition-colors ${
                      t.id === selectedTestId
                        ? "border-primary bg-primary-pale/60"
                        : "border-border bg-canvas hover:border-primary-border"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-ink">{t.title}</span>
                      <Badge variant="primary">{t.duration_minutes} min</Badge>
                    </div>
                    <p className="mt-1 text-ink-secondary">
                      {t.job_title} · Easy {t.easy_count} / Med {t.medium_count} / Hard{" "}
                      {t.hard_count} · Attempts: {t.attempts_count}
                    </p>
                  </button>
                ))}
              </div>

              {canCreate && selectedTest && (
                <form
                  onSubmit={(e) => void handleInviteCandidate(e)}
                  className="space-y-2.5 rounded-lg border border-primary-border bg-surface p-3 text-xs"
                >
                  <p className="font-semibold text-primary-deep">
                    Invite Applicant to &ldquo;{selectedTest.title}&rdquo;
                  </p>
                  {jobApps.length === 0 ? (
                    <p className="text-ink-muted">
                      No active applications found for {selectedTest.job_title} yet.
                    </p>
                  ) : (
                    <div className="flex flex-wrap gap-2">
                      <select
                        aria-label="Select candidate application to invite"
                        value={inviteAppId}
                        onChange={(e) => setInviteAppId(e.target.value)}
                        className="h-9 flex-1 rounded-md border border-border bg-surface px-2.5 text-xs text-ink"
                      >
                        {jobApps.map((a) => (
                          <option key={a.id} value={a.id}>
                            {a.candidate_name} ({a.candidate_email}) · {a.status}
                          </option>
                        ))}
                      </select>
                      <Button type="submit" size="sm">
                        Send Test Invite
                      </Button>
                    </div>
                  )}
                </form>
              )}
            </CardContent>
          </Card>
        </div>
      ) : (
        <div className="grid gap-5 lg:grid-cols-12">
          {canCreate && (
            <div className="space-y-5 lg:col-span-5">
              <Card>
                <CardHeader>
                  <CardTitle className="text-base">Add MCQ Item</CardTitle>
                </CardHeader>
                <CardContent>
                  <form onSubmit={(e) => void handleCreateQuestion(e)} className="space-y-2.5 text-xs">
                    <div className="grid grid-cols-2 gap-2">
                      <div>
                        <Label htmlFor="q-topic">Topic</Label>
                        <Input
                          id="q-topic"
                          required
                          value={topic}
                          onChange={(e) => setTopic(e.target.value)}
                        />
                      </div>
                      <div>
                        <Label htmlFor="q-diff">Difficulty</Label>
                        <select
                          id="q-diff"
                          value={difficulty}
                          onChange={(e) => setDifficulty(e.target.value as QuestionDifficultyValue)}
                          className="h-9 w-full rounded-md border border-border bg-surface px-2 text-xs text-ink"
                        >
                          <option value="easy">Easy</option>
                          <option value="medium">Medium</option>
                          <option value="hard">Hard</option>
                        </select>
                      </div>
                    </div>
                    <div>
                      <Label htmlFor="q-text">Question Prompt</Label>
                      <Textarea
                        id="q-text"
                        required
                        rows={2}
                        value={qText}
                        onChange={(e) => setQText(e.target.value)}
                      />
                    </div>
                    <div className="grid grid-cols-2 gap-2">
                      <Input
                        placeholder="Option A"
                        aria-label="Option A"
                        required
                        value={optA}
                        onChange={(e) => setOptA(e.target.value)}
                      />
                      <Input
                        placeholder="Option B"
                        aria-label="Option B"
                        required
                        value={optB}
                        onChange={(e) => setOptB(e.target.value)}
                      />
                      <Input
                        placeholder="Option C"
                        aria-label="Option C"
                        value={optC}
                        onChange={(e) => setOptC(e.target.value)}
                      />
                      <Input
                        placeholder="Option D"
                        aria-label="Option D"
                        value={optD}
                        onChange={(e) => setOptD(e.target.value)}
                      />
                    </div>
                    <div className="grid grid-cols-2 gap-2">
                      <div>
                        <Label htmlFor="q-ans">Correct Option Index (0-3)</Label>
                        <Input
                          id="q-ans"
                          type="number"
                          min={0}
                          max={3}
                          value={correctIdx}
                          onChange={(e) => setCorrectIdx(Number(e.target.value))}
                        />
                      </div>
                      <div>
                        <Label htmlFor="q-marks">Marks</Label>
                        <Input
                          id="q-marks"
                          type="number"
                          min={1}
                          value={marks}
                          onChange={(e) => setMarks(Number(e.target.value))}
                        />
                      </div>
                    </div>
                    <Button type="submit" size="sm" className="w-full">
                      Save Question
                    </Button>
                  </form>
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle className="text-base">Bulk CSV Import</CardTitle>
                  <CardDescription>
                    Columns: topic,difficulty,question_text,options_pipe,correct_option_index,marks
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <form onSubmit={(e) => void handleCsvImport(e)} className="space-y-2.5 text-xs">
                    <Textarea
                      rows={3}
                      aria-label="Bulk Question CSV"
                      value={csvImport}
                      onChange={(e) => setCsvImport(e.target.value)}
                      placeholder="topic,difficulty,question_text,options_pipe,correct_option_index,marks&#10;SQL,easy,Primary key allows NULL?,Yes|No,1,1"
                    />
                    <Button type="submit" size="sm" variant="outline" className="w-full">
                      Import CSV Questions
                    </Button>
                  </form>
                </CardContent>
              </Card>
            </div>
          )}

          <Card className={canCreate ? "lg:col-span-7" : "lg:col-span-12"}>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <CardTitle className="text-base">Company Question Bank</CardTitle>
                <select
                  aria-label="Filter difficulty"
                  value={diffFilter}
                  onChange={(e) => setDiffFilter(e.target.value)}
                  className="h-8 rounded-md border border-border bg-surface px-2 text-xs text-ink"
                >
                  <option value="">All Difficulties</option>
                  <option value="easy">Easy</option>
                  <option value="medium">Medium</option>
                  <option value="hard">Hard</option>
                </select>
              </div>
            </CardHeader>
            <CardContent className="space-y-2.5">
              {questions.map((q) => (
                <div
                  key={q.id}
                  className="rounded-lg border border-border bg-canvas p-3 text-xs"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <Badge variant="primary" className="mr-1.5">
                        {q.difficulty}
                      </Badge>
                      <span className="font-semibold text-ink">{q.topic}</span>
                    </div>
                    {canDelete && (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() =>
                          void deleteQuestionApi(q.id).then(() =>
                            setQuestions((prev) => prev.filter((item) => item.id !== q.id))
                          )
                        }
                      >
                        Remove
                      </Button>
                    )}
                  </div>
                  <p className="mt-1.5 font-medium text-ink">{q.question_text}</p>
                  <p className="mt-1 text-[11px] text-ink-muted">
                    Options: {q.options_json.join(" | ")} (Answer #{q.correct_option_index + 1})
                  </p>
                </div>
              ))}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
