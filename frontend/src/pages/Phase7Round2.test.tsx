import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/lib/api";
import * as AuthModule from "@/lib/auth";
import { CandidateAssessmentPage } from "@/pages/CandidateAssessmentPage";
import { Round2ReportPage } from "@/pages/Round2ReportPage";

function mockReviewerAuth() {
  vi.spyOn(AuthModule, "useAuth").mockReturnValue({
    user: {
      id: "u-rec",
      email: "recruiter@acme.example.test",
      full_name: "Priya Synth",
      portal_type: "staff",
      department: "Recruitment",
      phone_masked: "",
      is_active: true,
      company: {
        id: "c1",
        name: "Acme Staffing Demo (Synthetic)",
        slug: "acme-staffing-synth",
        company_type: "agency",
        subscription_plan: "enterprise",
        subscription_status: "active",
      },
      roles: ["Recruiter"],
      permissions: {
        "interviews.read": "own",
        "interviews.update": "own",
        "interviews.create": "own",
      },
    },
    loading: false,
    hasPermission: () => true,
    loginStaff: vi.fn(),
    loginClient: vi.fn(),
    registerCandidate: vi.fn(),
    loginCandidate: vi.fn(),
    completeSetupCode: vi.fn(),
    loginWithPasskey: vi.fn(),
    loginWithTotp: vi.fn(),
    registerPasskeyForCurrentUser: vi.fn(),
    logout: vi.fn(),
    refreshUser: vi.fn(),
  });
}

describe("Phase 7 M6 Round 2 Coding, Monaco Gate, Judge0 Sample Run & Plagiarism UI", () => {
  beforeEach(() => {
    if (!globalThis.ResizeObserver) {
      globalThis.ResizeObserver = class {
        observe() {}
        unobserve() {}
        disconnect() {}
      };
    }
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("blocks Round 2 workspace until instructions accepted then runs sample Judge0 test", async () => {
    const baseAttempt: api.AssessmentAttemptCandidateRecord = {
      id: "r2-1",
      application_id: "app-1",
      job_title: "Senior Python Engineer",
      assessment_id: "asmt-1",
      assessment_title: "Python Round 2 Suite",
      role_track: "python",
      role_track_label: "Python",
      instructions: "Complete coding and debugging tasks cleanly.",
      duration_minutes: 60,
      pass_mark_percent: "60.00",
      status: "invited",
      instructions_accepted: false,
      started_at: null,
      submitted_at: null,
      expires_at: null,
      total_score: "0.00",
      passed: false,
      copy_paste_count: 0,
      tab_switch_count: 0,
      ai_evaluation_summary: "",
      ai_evidence_json: {},
      problems: [
        {
          id: "prob-1",
          role_track: "python",
          role_track_label: "Python",
          task_type: "coding",
          task_type_label: "Coding",
          title: "Dedupe Keys",
          prompt: "Return unique sorted keys.",
          language: "python",
          judge0_language_id: 71,
          starter_code: "def dedupe_tenant_keys(keys):\n    return []\n",
          max_marks: 50,
          order_index: 1,
          sample_test_cases: [
            {
              id: "tc-1",
              label: "Sample 1",
              input_data: "['a', 'a']",
              expected_output: "['a']",
              order_index: 1,
            },
          ],
        },
      ],
      submissions: [],
      created_at: "2026-11-30T10:00:00Z",
    };

    vi.spyOn(api, "fetchCandidateAssessmentDetailApi").mockResolvedValue(baseAttempt);
    vi.spyOn(api, "startCandidateAssessmentApi").mockResolvedValue({
      ...baseAttempt,
      status: "in_progress",
      instructions_accepted: true,
      started_at: "2026-11-30T10:05:00Z",
      expires_at: "2026-11-30T11:05:00Z",
    });
    vi.spyOn(api, "runCandidateSampleTestsApi").mockResolvedValue({
      id: "sub-1",
      problem_id: "prob-1",
      problem_title: "Dedupe Keys",
      language: "python",
      source_code: "def dedupe_tenant_keys(keys):\n    return sorted(set(keys))\n",
      project_summary: "",
      submission_type: "run_sample",
      score_percent: "100.00",
      passed_cases: 1,
      total_cases: 1,
      execution_mode: "mock",
      sandbox_isolated: true,
      execution_results: [
        {
          id: "er-1",
          test_case_id: "tc-1",
          case_label: "Sample 1",
          is_hidden: false,
          judge0_token: "mock-tok-1",
          status_id: 3,
          status_description: "Accepted",
          stdout: "['a']",
          stderr: "",
          compile_output: "",
          execution_time_ms: 14,
          memory_kb: 4096,
          passed: true,
        },
      ],
      created_at: "2026-11-30T10:06:00Z",
    });

    render(
      <MemoryRouter initialEntries={["/candidate/assessments/r2-1"]}>
        <Routes>
          <Route path="/candidate/assessments/:attemptId" element={<CandidateAssessmentPage />} />
        </Routes>
      </MemoryRouter>
    );

    const startBtn = await screen.findByRole("button", {
      name: /Accept Instructions & Open Workspace/i,
    });
    expect(startBtn).toBeDisabled();

    fireEvent.click(screen.getByRole("checkbox"));
    expect(startBtn).toBeEnabled();
    fireEvent.click(startBtn);

    const editor = await screen.findByLabelText("Code editor for Dedupe Keys");
    fireEvent.change(editor, {
      target: { value: "def dedupe_tenant_keys(keys):\n    return sorted(set(keys))\n" },
    });

    fireEvent.click(screen.getByRole("button", { name: "Run Sample Tests" }));
    await waitFor(() => {
      expect(screen.getByText(/MOCK Sandbox · 1\/1 Passed/i)).toBeInTheDocument();
    });
  });

  it("renders Round2ReportPage plagiarism warning and rejects blank reviewer feedback", async () => {
    mockReviewerAuth();
    vi.spyOn(api, "fetchRound2AssignmentDetailApi").mockResolvedValue({
      id: "r2-copy",
      application_id: "app-2",
      candidate_id: "cand-2",
      candidate_name: "Rohan Copycat",
      candidate_email: "copy@acme.example.test",
      job_id: "job-1",
      job_title: "Senior Python Engineer",
      assessment_id: "asmt-1",
      assessment_title: "Python Round 2 Suite",
      role_track: "python",
      role_track_label: "Python",
      pass_mark_percent: "60.00",
      assigned_reviewer_id: null,
      assigned_reviewer_name: "",
      status: "passed",
      instructions_accepted: true,
      started_at: "2026-11-30T10:00:00Z",
      submitted_at: "2026-11-30T10:20:00Z",
      expires_at: "2026-11-30T11:00:00Z",
      total_score: "80.00",
      passed: true,
      copy_paste_count: 3,
      tab_switch_count: 2,
      integrity_events_json: [],
      plagiarism_flagged: true,
      max_plagiarism_percent: "91.50",
      ai_evaluation_summary: "Scored 80% with plagiarism alert flagged.",
      ai_evidence_json: { tasks: [{ problem_id: "p1", title: "Task 1", task_type: "coding", score_percent: 100, max_marks: 50, summary: "Passed" }] },
      ai_model_version: "mock-gpt4o-mini-2026-v1",
      reviewer_notes: "",
      reviewed_by_id: null,
      reviewed_at: null,
      problems: [],
      submissions: [
        {
          id: "sub-copy",
          problem_id: "p1",
          problem_title: "Dedupe Keys",
          task_type: "coding",
          language: "python",
          source_code: "def dedupe(items): return sorted(set(items))",
          project_summary: "",
          submission_type: "final_submit",
          score_percent: "100.00",
          passed_cases: 2,
          total_cases: 2,
          execution_mode: "mock",
          sandbox_isolated: true,
          execution_results: [],
          plagiarism_findings: [
            {
              id: "pf-1",
              submission_id: "sub-copy",
              matched_submission_id: "sub-alpha",
              matched_candidate_name: "Alpha Synth",
              matched_candidate_email: "alpha@acme.example.test",
              similarity_percent: "91.50",
              flagged: true,
              summary: "91.50% similarity matched",
              created_at: "2026-11-30T10:20:00Z",
            },
          ],
          created_at: "2026-11-30T10:20:00Z",
        },
      ],
      created_at: "2026-11-30T09:50:00Z",
    });

    render(
      <MemoryRouter initialEntries={["/app/round2/r2-copy"]}>
        <Routes>
          <Route path="/app/round2/:attemptId" element={<Round2ReportPage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText(/High Code Similarity Alert \(91.50% match\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Copy\/Paste: 3 · Tab Switches: 2/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Save Reviewer Feedback" }));
    expect(
      await screen.findByText(/Written reviewer feedback notes are mandatory/i)
    ).toBeInTheDocument();
  });
});
