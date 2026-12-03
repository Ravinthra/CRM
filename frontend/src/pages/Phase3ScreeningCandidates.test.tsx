import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import * as api from "@/lib/api";
import { AuthProvider } from "@/lib/auth";
import * as AuthModule from "@/lib/auth";
import { CandidateProfilePage } from "@/pages/CandidateProfilePage";
import { ScreeningBoardPage } from "@/pages/ScreeningBoardPage";

describe("Phase 3 M3 Screening Board, Evidence, Blind Mode & Candidate Timeline", () => {
  it("renders ScreeningBoardPage cards, evidence, blind redaction, and rejects empty override reason", async () => {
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
          name: "Acme Staffing",
          slug: "acme-staffing-synth",
          company_type: "agency",
          subscription_plan: "enterprise",
          subscription_status: "active",
        },
        roles: ["Recruiter"],
        permissions: {
          "jobs.read": "own",
          "candidates.read": "own",
          "candidates.update": "own",
          "screening.read": "own",
          "screening.override": "own",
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

    vi.spyOn(api, "fetchJobsApi").mockResolvedValueOnce([
      {
        id: "job-1",
        title: "Blind Backend Engineer",
        slug: "blind-backend-engineer",
        department: "Engineering",
        description: "Python Django role",
        skills_json: ["Python", "Django"],
        min_experience_years: 3,
        max_experience_years: 6,
        qualification: "B.Tech",
        salary_min_inr: 1200000,
        salary_max_inr: 1800000,
        location: "Chennai",
        openings_count: 1,
        is_agency_job: false,
        blind_screening_enabled: true,
        screening_weights_json: {
          skills: 40,
          experience: 25,
          projects: 15,
          qualification: 10,
          other_requirements: 10,
        },
        screening_cutoff_score: 60,
        status: "open",
        publish_to_career_page: true,
        publish_to_job_feeds: true,
        publish_to_whatsapp: false,
        created_by_email: "recruiter@acme.example.test",
        approved_by_email: "hr@acme.example.test",
        approved_at: null,
        published_at: null,
        applications_count: 1,
        rounds: [],
        status_history: [],
        created_at: "2026-11-28T00:00:00Z",
        updated_at: "2026-11-28T00:00:00Z",
      },
    ]);
    vi.spyOn(api, "fetchFlaggedScreeningApi").mockResolvedValueOnce([]);
    vi.spyOn(api, "fetchAiEvaluationsApi").mockResolvedValueOnce([]);
    vi.spyOn(api, "fetchJobScreeningApi").mockResolvedValueOnce([
      {
        id: "scr-1",
        job_id: "job-1",
        job_title: "Blind Backend Engineer",
        blind_screening_enabled: true,
        blind_redacted: true,
        application_id: "app-1",
        application_status: "screened",
        candidate_id: "cand-1",
        candidate_name: "Candidate #AB12CD",
        candidate_email: "redacted@blind-mode.invalid",
        candidate_phone_masked: "+91**********",
        college_name: "[Redacted in Blind Mode]",
        candidate_experience_years: 2.5,
        candidate_qualification: "B.Tech",
        model_version: "mock-gpt4o-mini-2026-v1",
        match_score: 54.5,
        component_scores_json: { scores: { skills: 50 } },
        matched_skills_json: ["Python"],
        missing_skills_json: ["Django"],
        experience_gap_years: 0.5,
        evidence_lines_json: [{ line_no: 3, text: "Skills: Python, SQL" }],
        reason_summary: "Score 54.5% -> Recruiter Review.",
        recommended_outcome: "recruiter_review",
        final_outcome: "recruiter_review",
        fake_cv_flagged: false,
        fake_cv_flags_json: [],
        similarity_score: 0,
        similarity_matched_application_id: null,
        overridden_by_email: "",
        override_reason: "",
        overridden_at: null,
        screened_at: "2026-11-28T00:00:00Z",
      },
    ]);
    const overrideSpy = vi.spyOn(api, "overrideScreeningApi");

    render(
      <MemoryRouter>
        <ScreeningBoardPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("Candidate #AB12CD")).toBeInTheDocument();
    });
    expect(screen.getByText(/Blind Mode: Name & College Hidden Until Shortlisted/i)).toBeInTheDocument();
    expect(screen.getByText(/Skills: Python, SQL/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Override" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm Override" }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/Written reason is mandatory/i);
    });
    expect(overrideSpy).not.toHaveBeenCalled();
  });

  it("renders CandidateProfilePage timeline events cleanly", async () => {
    vi.restoreAllMocks();
    vi.spyOn(api, "fetchCandidateDetailApi").mockResolvedValueOnce({
      id: "cand-2",
      full_name: "Kavya Synth",
      email: "kavya@synth.invalid",
      phone_masked: "+91******7001",
      primary_source_code: "career_page",
      location: "Chennai",
      total_experience_years: 4,
      current_role: "Backend Engineer",
      current_company: "",
      highest_qualification: "B.Tech / B.E.",
      college_name: "Anna University",
      expected_ctc_inr: null,
      notice_period_days: null,
      summary: "Built Django APIs",
      projects_json: [],
      work_history_json: [],
      parsed_cv_source: "pdfplumber",
      parsed_cv_at: "2026-11-28T00:00:00Z",
      is_talent_pool: true,
      blind_redacted: false,
      skills: [
        {
          id: "sk-1",
          name: "Python",
          normalized_name: "python",
          proficiency: "intermediate",
          years_experience: null,
          source: "cv_parsed",
          is_verified: false,
        },
      ],
      talent_pool_entries: [],
      applications: [],
      created_at: "2026-11-28T00:00:00Z",
      updated_at: "2026-11-28T00:00:00Z",
    });
    vi.spyOn(api, "fetchCandidateTimelineApi").mockResolvedValueOnce({
      candidate_id: "cand-2",
      candidate_name: "Kavya Synth",
      blind_redacted: false,
      events: [
        {
          timestamp: "2026-11-28T10:00:00Z",
          event_type: "ai_screening",
          title: "AI Screening (Python Role): 82% -> shortlisted",
          details: "Matched Python, Django.",
        },
      ],
    });

    render(
      <AuthProvider>
        <MemoryRouter initialEntries={["/app/candidates/cand-2"]}>
          <Routes>
            <Route path="/app/candidates/:candidateId" element={<CandidateProfilePage />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Kavya Synth")).toBeInTheDocument();
    });
    expect(screen.getByText(/AI Screening \(Python Role\): 82%/)).toBeInTheDocument();
    expect(screen.getByText(/Parser: pdfplumber/i)).toBeInTheDocument();
  });
});
