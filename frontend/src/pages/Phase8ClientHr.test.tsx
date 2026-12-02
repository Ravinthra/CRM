import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/lib/api";
import * as AuthModule from "@/lib/auth";
import { ClientPortalPage } from "@/pages/ClientPortalPage";
import { HireConfidenceDecisionPage } from "@/pages/HireConfidenceDecisionPage";

function buildAuthStub(
  roles: string[],
  permissions: Record<string, "all" | "team" | "own" | "assigned">
) {
  return {
    user: {
      id: "u-test",
      email: "user@acme.example.test",
      full_name: "Test Synth User",
      portal_type: (roles.includes("Client") ? "client" : "staff") as "client" | "staff",
      department: "HR",
      phone_masked: "",
      is_active: true,
      company: {
        id: "c1",
        name: "Acme Staffing Demo (Synthetic)",
        slug: "acme-staffing-synth",
        company_type: "agency" as const,
        subscription_plan: "enterprise",
        subscription_status: "active",
      },
      roles,
      permissions,
    },
    loading: false,
    hasPermission: (perm: string) => Boolean(permissions[perm]),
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
  };
}

const sampleHistory: api.ApplicationFullHistoryResponse = {
  application: {
    id: "app-1",
    status: "client_approved",
    applied_at: "2026-12-01T08:00:00Z",
    job_id: "job-1",
    job_title: "Principal Backend Architect",
    job_department: "Engineering",
    is_agency_job: true,
  },
  candidate: {
    id: "cand-1",
    full_name: "Kavya Synth",
    current_role: "Senior Python Engineer",
    total_experience_years: 6,
    highest_education: "B.Tech CSE",
    current_location: "Bengaluru",
    notice_period_days: 30,
    expected_salary_inr: 2400000,
    skills: ["Python", "Django", "MySQL 8"],
  },
  screening: {
    id: "sc-1",
    match_score: 86,
    final_outcome: "shortlisted",
    recommended_outcome: "shortlisted",
    matched_skills: ["Python", "Django", "MySQL 8"],
    missing_skills: [],
    experience_gap_years: 0,
    evidence_lines: [],
    reason_summary: "Strong multi-tenant Django and MySQL 8 expertise.",
    fake_cv_flagged: false,
    override_reason: "",
  },
  aptitude: {
    id: "apt-1",
    test_title: "Backend Quantitative",
    status: "submitted",
    score_percentage: 82,
    integrity_score: 96,
    integrity_review_status: "cleared_valid",
    violation_count: 0,
    passed: true,
    review_decision_reason: "",
  },
  round1: {
    id: "iv-1",
    title: "AI Round 1",
    status: "completed",
    passed: true,
    scorecard: {
      technical_score: 84,
      problem_solving_score: 80,
      practical_score: 82,
      communication_score: 88,
      confidence_score: 85,
      weighted_total_score: 83.1,
      passed: true,
      strengths: ["Clean indexing strategy"],
      weak_areas: [],
      summary_reason: "Strong Round 1 engineering answers.",
    },
    recording_available: true,
  },
  round2: {
    id: "r2-1",
    assessment_title: "Python Round 2",
    role_track: "python",
    status: "submitted",
    total_score: 88,
    passed: true,
    copy_paste_count: 0,
    tab_switch_count: 0,
    plagiarism_flagged: false,
    max_plagiarism_percent: 4,
    ai_evaluation_summary: "Passed coding & project tests cleanly.",
    reviewer_notes: "",
  },
  client_reviews: [
    {
      share_id: "sh-1",
      client_name: "Acme Key Client",
      status: "approved",
      allow_recording_access: false,
      share_note: "Recommended for final HR round.",
      decision_comment: "Great architectural maturity.",
      decided_at: "2026-12-01T09:00:00Z",
      feedback_entries: [],
    },
  ],
  latest_hire_confidence_report: null,
  hr_interviews: [],
  hr_feedback: [],
  status_history: [],
};

describe("Phase 8 M7 Client Portal & HR Decision UI", () => {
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

  it("requires written reason on Client Portal reject and submits client approval", async () => {
    vi.spyOn(AuthModule, "useAuth").mockReturnValue(buildAuthStub(["Client"], { "jobs.approve": "own" }));
    vi.spyOn(api, "fetchPasskeysApi").mockResolvedValue([]);

    const baseShare: api.SharedCandidateRecordItem = {
      id: "sh-1",
      client_id: "cl-1",
      client_name: "Acme Key Client",
      application_id: "app-1",
      application_status: "round2_passed",
      candidate_id: "cand-1",
      candidate_name: "Kavya Synth",
      candidate_role: "Senior Python Engineer",
      job_id: "job-1",
      job_title: "Principal Backend Architect",
      shared_by_name: "Priya Synth",
      share_note: "Strong Round 2 score.",
      allow_recording_access: false,
      status: "shared",
      decision_comment: "",
      decided_at: null,
      stage_summary: {
        screening_score: 86,
        aptitude_score: 82,
        integrity_score: 96,
        round1_score: 83.1,
        round2_score: 88,
      },
      feedback_entries: [],
      created_at: "2026-12-01T08:30:00Z",
    };

    vi.spyOn(api, "fetchClientPortalSummaryApi").mockResolvedValue({
      portal_scope: "client",
      user: {
        id: "u-cl",
        email: "client@acme.example.test",
        full_name: "Rohan Client",
        portal_type: "client",
        department: "",
        phone_masked: "",
        is_active: true,
        company: {
          id: "c1",
          name: "Acme Staffing Demo",
          slug: "acme-staffing-synth",
          company_type: "agency",
          subscription_plan: "enterprise",
          subscription_status: "active",
        },
        roles: ["Client"],
        permissions: {},
      },
      company: {
        id: "c1",
        name: "Acme Staffing Demo",
        slug: "acme-staffing-synth",
        company_type: "agency",
        subscription_plan: "enterprise",
        subscription_status: "active",
      },
      phase_note: "Isolated client review portal",
    });
    vi.spyOn(api, "fetchClientPortalJobsApi").mockResolvedValue([]);
    vi.spyOn(api, "fetchClientPortalJobRequestsApi").mockResolvedValue([]);
    vi.spyOn(api, "fetchClientOffersApi").mockResolvedValue([]);
    vi.spyOn(api, "fetchClientAnalyticsApi").mockRejectedValue(new Error("skip"));
    vi.spyOn(api, "fetchClientSharedCandidatesApi").mockResolvedValue([baseShare]);
    vi.spyOn(api, "fetchClientSharedCandidateDetailApi").mockResolvedValue({
      share: baseShare,
      history: sampleHistory,
    });
    const decisionSpy = vi
      .spyOn(api, "submitClientSharedCandidateDecisionApi")
      .mockResolvedValue({
        share: { ...baseShare, status: "approved", decision_comment: "Proceed to HR" },
        feedback: {
          id: "fb-1",
          author_name: "Rohan Client",
          action: "approved",
          comment: "Proceed to HR",
          created_at: "2026-12-01T09:15:00Z",
        },
      });

    render(
      <MemoryRouter>
        <ClientPortalPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText(/Check Permitted Recording/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Reject Candidate" }));
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/mandatory/i);
    });
    expect(decisionSpy).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText(/Client Review Comment/i), {
      target: { value: "Proceed to HR" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Approve for HR Interview" }));

    await waitFor(() => {
      expect(decisionSpy).toHaveBeenCalledWith("sh-1", {
        action: "approved",
        comment: "Proceed to HR",
      });
    });
  });

  it("blocks Recruiter from saving final HR decision while allowing HR Manager with reason", async () => {
    vi.spyOn(AuthModule, "useAuth").mockReturnValue(
      buildAuthStub(["Recruiter"], { "interviews.read": "own", "interviews.create": "own" })
    );
    vi.spyOn(api, "fetchApplicationFullHistoryApi").mockResolvedValue(sampleHistory);

    const view = render(
      <MemoryRouter initialEntries={["/app/hr-interviews/app-1"]}>
        <Routes>
          <Route path="/app/hr-interviews/:applicationId" element={<HireConfidenceDecisionPage />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText(/Read-only for your current role/i)).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: "Save HR Decision" })).not.toBeInTheDocument();

    view.unmount();

    vi.spyOn(AuthModule, "useAuth").mockReturnValue(
      buildAuthStub(["HR Manager"], {
        "interviews.read": "all",
        "interviews.create": "all",
        "interviews.approve": "all",
      })
    );
    const saveSpy = vi.spyOn(api, "submitHrFinalDecisionApi").mockResolvedValue({
      application_status: "selected",
      feedback: {
        id: "hrfb-1",
        application_id: "app-1",
        hr_interview_id: null,
        author_name: "Vikram Synth",
        decision: "selected",
        communication_rating: 5,
        culture_fit_rating: 5,
        compensation_alignment: "24 LPA aligned",
        feedback_notes: "Strong leadership and architectural ownership.",
        decision_reason: "Passed all stages with high confidence.",
        created_at: "2026-12-01T10:00:00Z",
      },
      hr_interview: null,
    });

    render(
      <MemoryRouter initialEntries={["/app/hr-interviews/app-1"]}>
        <Routes>
          <Route path="/app/hr-interviews/:applicationId" element={<HireConfidenceDecisionPage />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Save HR Decision" })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Save HR Decision" }));
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/feedback notes are mandatory/i);
    });
    expect(saveSpy).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText(/HR Interview Feedback Notes/i), {
      target: { value: "Strong leadership and architectural ownership." },
    });
    fireEvent.change(screen.getByLabelText(/Written Decision Reason/i), {
      target: { value: "Passed all stages with high confidence." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save HR Decision" }));

    await waitFor(() => {
      expect(saveSpy).toHaveBeenCalledWith(
        "app-1",
        expect.objectContaining({
          decision: "selected",
          feedback_notes: "Strong leadership and architectural ownership.",
          decision_reason: "Passed all stages with high confidence.",
        })
      );
    });
  });
});
