import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import * as api from "@/lib/api";
import * as AuthModule from "@/lib/auth";
import { AptitudeBuilderPage } from "@/pages/AptitudeBuilderPage";
import { CandidateAptitudePage } from "@/pages/CandidateAptitudePage";
import { ProctoringReviewPage } from "@/pages/ProctoringReviewPage";

function mockStaffAuth() {
  vi.spyOn(AuthModule, "useAuth").mockReturnValue({
    user: {
      id: "u1",
      email: "recruiter@acme.example.test",
      full_name: "Recruiter Synth",
      portal_type: "staff",
      department: "Engineering",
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
        "aptitude.read": "all",
        "aptitude.create": "all",
        "proctoring.read": "all",
        "proctoring.review": "all",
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

describe("Phase 5 M4 Aptitude Builder, Proctoring Readiness Gate & Human Review", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("keeps Start Proctored Test disabled on CandidateAptitudePage until device & consent checks pass", async () => {
    vi.spyOn(api, "fetchCandidateAptitudeDetailApi").mockResolvedValueOnce({
      id: "att-1",
      test_id: "test-1",
      test_title: "Backend Python Aptitude",
      instructions: "Enable cam, mic, screen share, ID photo, and DPDP consent.",
      job_title: "Senior Python Engineer",
      duration_minutes: 20,
      invite_expires_at: "2026-12-10T00:00:00Z",
      status: "invited",
      camera_ready: false,
      microphone_ready: false,
      screen_share_ready: false,
      id_photo_checked: false,
      rules_accepted: false,
      recording_consent_accepted: false,
      started_at: null,
      deadline_at: null,
      submitted_at: null,
      total_questions: 6,
      correct_count: 0,
      wrong_count: 0,
      skipped_count: 0,
      score_percentage: 0,
      violation_count: 0,
      integrity_score: 100,
      is_flagged: false,
      strike_action_applied: "",
      integrity_review_status: "not_required",
      passed: false,
      strike_policy: "freeze",
      question_paper: [],
      saved_answers: {},
      violations: [],
    });

    render(
      <MemoryRouter initialEntries={["/candidate/aptitude/att-1"]}>
        <Routes>
          <Route path="/candidate/aptitude/:attemptId" element={<CandidateAptitudePage />} />
        </Routes>
      </MemoryRouter>
    );

    const startBtn = await screen.findByRole("button", { name: "Start Proctored Test" });
    expect(startBtn).toBeDisabled();
  });

  it("renders AptitudeBuilderPage tests & ProctoringReviewPage rejects empty review reason", async () => {
    mockStaffAuth();
    vi.spyOn(api, "fetchJobsApi").mockResolvedValueOnce([]);
    vi.spyOn(api, "fetchAptitudeTestsApi").mockResolvedValueOnce([
      {
        id: "t-1",
        job_id: "j-1",
        job_title: "Senior Python Engineer",
        title: "M4 Sample Assessment",
        instructions: "Follow rules",
        duration_minutes: 20,
        pass_mark_percent: 50,
        easy_count: 2,
        medium_count: 2,
        hard_count: 2,
        randomize_questions: true,
        invite_validity_hours: 72,
        is_active: true,
        attempts_count: 1,
        created_at: "2026-11-30T00:00:00Z",
      },
    ]);
    vi.spyOn(api, "fetchQuestionsApi").mockResolvedValueOnce([]);
    vi.spyOn(api, "fetchJobApplicationsApi").mockResolvedValueOnce([]);

    const { unmount } = render(
      <MemoryRouter>
        <AptitudeBuilderPage />
      </MemoryRouter>
    );
    await waitFor(() => expect(screen.getByText("M4 Sample Assessment")).toBeInTheDocument());
    unmount();

    vi.spyOn(api, "fetchProctoringAttemptsApi").mockResolvedValueOnce([
      {
        id: "att-frozen",
        test_id: "t-1",
        test_title: "M4 Sample Assessment",
        job_id: "j-1",
        job_title: "Senior Python Engineer",
        duration_minutes: 20,
        application_id: "app-1",
        application_status: "under_integrity_review",
        candidate_id: "cand-1",
        candidate_name: "Kavya Synth",
        candidate_email: "candidate@acme.example.test",
        invite_token: "tok-1",
        invite_expires_at: "2026-12-01T00:00:00Z",
        status: "frozen",
        camera_ready: true,
        microphone_ready: true,
        screen_share_ready: true,
        id_photo_checked: true,
        rules_accepted: true,
        recording_consent_accepted: true,
        started_at: "2026-11-30T00:00:00Z",
        deadline_at: "2026-11-30T00:20:00Z",
        submitted_at: "2026-11-30T00:05:00Z",
        total_questions: 6,
        correct_count: 5,
        wrong_count: 1,
        skipped_count: 0,
        score_percentage: 83.33,
        total_time_seconds: 120,
        violation_count: 3,
        integrity_score: 65,
        is_flagged: true,
        strike_action_applied: "freeze",
        integrity_review_status: "pending_review",
        reviewed_by_email: "",
        review_decision_reason: "",
        reviewed_at: null,
        passed: false,
        violations: [
          {
            id: "v-1",
            violation_type: "tab_switch",
            strike_number: 1,
            points_deducted: 10,
            evidence_type: "screenshot",
            has_evidence: true,
            evidence_content_type: "image/png",
            evidence_size_bytes: 128,
            is_eye_gaze_only: false,
            details: "Switched tab",
            occurred_at: "2026-11-30T00:02:00Z",
          },
        ],
        answers: [],
        created_at: "2026-11-30T00:00:00Z",
      },
    ]);

    render(
      <MemoryRouter>
        <ProctoringReviewPage />
      </MemoryRouter>
    );
    await waitFor(() => expect(screen.getAllByText(/Kavya Synth/).length).toBeGreaterThan(0));

    fireEvent.click(screen.getByRole("button", { name: "Save Integrity Decision" }));
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(/Written reason is mandatory/i)
    );
  });
});
