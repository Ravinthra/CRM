import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/lib/api";
import * as AuthModule from "@/lib/auth";
import { CandidateInterviewPage } from "@/pages/CandidateInterviewPage";
import { InterviewDetailPage } from "@/pages/InterviewDetailPage";

function mockStaffAuth() {
  vi.spyOn(AuthModule, "useAuth").mockReturnValue({
    user: {
      id: "u-int",
      email: "interviewer@acme.example.test",
      full_name: "Arjun Synth (Acme Interviewer)",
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
      roles: ["Interviewer"],
      permissions: {
        "interviews.read": "assigned",
        "interviews.update": "assigned",
        "recordings.read": "assigned",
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

describe("Phase 6 M5 Scheduling, Explicit Recording Consent & Round 1 Scorecard UI", () => {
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

  it("blocks Start AI Round 1 Interview on CandidateInterviewPage until explicit I agree consent", async () => {
    vi.spyOn(api, "fetchCandidateInterviewDetailApi").mockResolvedValue({
      id: "iv-1",
      application_id: "app-1",
      job_id: "job-1",
      job_title: "Senior Python Engineer",
      interviewer_name: "Arjun Synth",
      round_number: 1,
      round_type: "ai_round_1",
      title: "Round 1 AI Technical Interview",
      mode: "ai_voice_video",
      status: "scheduled",
      question_count: 8,
      duration_minutes: 25,
      scheduled_start_at: "2026-12-05T10:00:00Z",
      scheduled_end_at: "2026-12-05T10:25:00Z",
      calendar_provider: "microsoft_outlook",
      meeting_link: "https://teams.microsoft.com/l/meetup-join/mock-iv1",
      reschedule_count: 0,
      no_show_count: 0,
      can_book: false,
      can_reschedule: true,
      recording_consent_accepted: false,
      recording_consent_at: null,
      recording_withdrawn_at: null,
      current_question_index: 0,
      started_at: null,
      completed_at: null,
      passed: false,
      questions: [
        { index: 0, dimension: "technical", question_text: "Explain Python async.", is_followup: false },
      ],
      transcript: null,
      scorecard: null,
      created_at: "2026-12-01T10:00:00Z",
    });
    vi.spyOn(api, "fetchCandidateInterviewsApi").mockResolvedValue({
      interviews: [],
      available_slots: [],
    });

    const consentSpy = vi.spyOn(api, "submitCandidateInterviewConsentApi").mockResolvedValue({
      id: "iv-1",
      application_id: "app-1",
      job_id: "job-1",
      job_title: "Senior Python Engineer",
      interviewer_name: "Arjun Synth",
      round_number: 1,
      round_type: "ai_round_1",
      title: "Round 1 AI Technical Interview",
      mode: "ai_voice_video",
      status: "scheduled",
      question_count: 8,
      duration_minutes: 25,
      scheduled_start_at: "2026-12-05T10:00:00Z",
      scheduled_end_at: "2026-12-05T10:25:00Z",
      calendar_provider: "microsoft_outlook",
      meeting_link: "https://teams.microsoft.com/l/meetup-join/mock-iv1",
      reschedule_count: 0,
      no_show_count: 0,
      can_book: false,
      can_reschedule: true,
      recording_consent_accepted: true,
      recording_consent_at: "2026-12-05T09:59:00Z",
      recording_withdrawn_at: null,
      current_question_index: 0,
      started_at: null,
      completed_at: null,
      passed: false,
      questions: [
        { index: 0, dimension: "technical", question_text: "Explain Python async.", is_followup: false },
      ],
      transcript: null,
      scorecard: null,
      created_at: "2026-12-01T10:00:00Z",
    });

    render(
      <MemoryRouter initialEntries={["/candidate/interviews/iv-1"]}>
        <Routes>
          <Route path="/candidate/interviews/:interviewId" element={<CandidateInterviewPage />} />
        </Routes>
      </MemoryRouter>
    );

    const startBtn = await screen.findByRole("button", { name: /Start AI Round 1 Interview/i });
    expect(startBtn).toBeDisabled();

    fireEvent.click(
      screen.getByRole("button", { name: /I agree .* Consent to Recording/i })
    );
    await waitFor(() => expect(consentSpy).toHaveBeenCalledWith("iv-1", true));
    await waitFor(() => expect(startBtn).toBeEnabled());
  });

  it("renders InterviewDetailPage weighted scorecard and restricts Management recordings gracefully", async () => {
    mockStaffAuth();
    vi.spyOn(api, "fetchInterviewDetailApi").mockResolvedValueOnce({
      id: "iv-2",
      company_id: "c1",
      application_id: "app-2",
      job_id: "job-1",
      job_title: "Senior Python Engineer",
      candidate_id: "cand-1",
      candidate_name: "Kavya Synth",
      candidate_email: "candidate@acme.example.test",
      interviewer_id: "u-int",
      interviewer_name: "Arjun Synth",
      scheduled_by_name: "Meera Synth",
      slot_id: null,
      round_number: 1,
      round_type: "ai_round_1",
      title: "Round 1 AI Technical Interview",
      mode: "ai_voice_video",
      status: "completed",
      question_count: 8,
      duration_minutes: 25,
      scheduled_start_at: "2026-12-05T10:00:00Z",
      scheduled_end_at: "2026-12-05T10:25:00Z",
      calendar_provider: "google_calendar",
      calendar_sync_mode: "mock",
      external_calendar_event_id: "gcal-123",
      meeting_link: "https://meet.google.com/mock-iv2",
      reschedule_count: 1,
      no_show_count: 0,
      recording_consent_accepted: true,
      recording_consent_at: "2026-12-05T10:00:00Z",
      recording_withdrawn_at: null,
      started_at: "2026-12-05T10:00:00Z",
      completed_at: "2026-12-05T10:22:00Z",
      passed: true,
      scorecard: {
        id: "sc-1",
        technical_score: 82,
        problem_solving_score: 76,
        practical_score: 80,
        communication_score: 75,
        confidence_score: 78,
        weighted_total_score: 79.0,
        passed: true,
        strengths_json: ["Strong MySQL 8 indexing explanation"],
        weak_areas_json: [],
        evidence_json: [],
        summary_reason: "Round 1 AI interview scored 79.0% (PASS >= 60%).",
        model_version: "mock-gpt4o-mini-2026-v1",
        ai_evaluation_id: "eval-1",
        human_reviewer_name: "",
        human_notes: "",
        human_reviewed_at: null,
        created_at: "2026-12-05T10:22:00Z",
      },
      transcript: null,
      recordings: [],
      can_view_recordings: false,
      created_at: "2026-12-05T09:00:00Z",
    });

    render(
      <MemoryRouter initialEntries={["/app/interviews/iv-2"]}>
        <Routes>
          <Route path="/app/interviews/:interviewId" element={<InterviewDetailPage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText(/79%/)).toBeInTheDocument();
    expect(
      screen.getByText(/Recordings and transcripts are restricted for your role/i)
    ).toBeInTheDocument();
  });
});
