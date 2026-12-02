import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ChatbotWidget } from "@/components/ChatbotWidget";
import * as api from "@/lib/api";
import * as AuthModule from "@/lib/auth";
import { ChatbotInboxPage } from "@/pages/ChatbotInboxPage";

describe("Phase 4 Web Chatbot Widget & Staff Handoff/WhatsApp Console", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("opens ChatbotWidget, switches English/Tamil/Hindi, and triggers quick actions", async () => {
    const baseSession: api.ChatbotSessionRecord = {
      id: "sess-1",
      company_slug: "acme-staffing-synth",
      company_name: "Acme Staffing Demo (Synthetic)",
      job_id: "job-1",
      job_slug: "senior-python-engineer-acme",
      job_title: "Senior Python Backend Engineer",
      candidate_id: null,
      application_id: null,
      channel: "web",
      language: "en",
      identity_verified: false,
      state: "greeting",
      collected_data_json: {},
      preferred_slot_note: "",
      handoff_requested: false,
      handoff_reason: "",
      handoff_resolved: false,
      messages: [
        {
          id: "m-1",
          sender: "bot",
          language: "en",
          intent: "greeting",
          text: "Welcome to Acme Staffing Demo (Synthetic) Recruitment Assistant!",
          created_at: "2026-11-28T00:00:00Z",
        },
      ],
      created_at: "2026-11-28T00:00:00Z",
      updated_at: "2026-11-28T00:00:00Z",
    };

    const startSpy = vi
      .spyOn(api, "startPublicChatbotSessionApi")
      .mockResolvedValueOnce(baseSession);

    const turnSpy = vi
      .spyOn(api, "sendPublicChatbotMessageApi")
      .mockResolvedValueOnce({
        session: {
          ...baseSession,
          language: "ta",
          messages: [
            ...baseSession.messages,
            {
              id: "m-2",
              sender: "bot",
              language: "ta",
              intent: "language_switch",
              text: "மொழி தமிழுக்கு மாற்றப்பட்டது.",
              created_at: "2026-11-28T00:01:00Z",
            },
          ],
        },
        reply: "மொழி தமிழுக்கு மாற்றப்பட்டது.",
        screening: null,
      })
      .mockResolvedValueOnce({
        session: {
          ...baseSession,
          language: "hi",
          messages: [
            ...baseSession.messages,
            {
              id: "m-3",
              sender: "bot",
              language: "hi",
              intent: "language_switch",
              text: "भाषा हिंदी में बदल दी गई है।",
              created_at: "2026-11-28T00:02:00Z",
            },
          ],
        },
        reply: "भाषा हिंदी में बदल दी गई है।",
        screening: null,
      })
      .mockResolvedValueOnce({
        session: {
          ...baseSession,
          language: "hi",
          state: "collect_identity",
          messages: [
            ...baseSession.messages,
            {
              id: "m-4",
              sender: "bot",
              language: "hi",
              intent: "intake",
              text: "कृपया अपना पूरा नाम, ईमेल, +91 मोबाइल नंबर और DPDP सहमति साझा करें",
              created_at: "2026-11-28T00:03:00Z",
            },
          ],
        },
        reply: "कृपया अपना पूरा नाम, ईमेल, +91 मोबाइल नंबर और DPDP सहमति साझा करें",
        screening: null,
      });

    render(
      <MemoryRouter>
        <ChatbotWidget
          companySlug="acme-staffing-synth"
          jobSlug="senior-python-engineer-acme"
          jobTitle="Senior Python Backend Engineer"
        />
      </MemoryRouter>
    );

    fireEvent.click(screen.getByRole("button", { name: /Chat Assistant/i }));
    await waitFor(() => expect(startSpy).toHaveBeenCalledTimes(1));
    expect(screen.getByText(/Welcome to Acme Staffing/i)).toBeInTheDocument();

    // Switch to Tamil and then Hindi
    fireEvent.click(screen.getByRole("button", { name: "தமிழ்" }));
    await waitFor(() => expect(screen.getByText(/மொழி தமிழுக்கு மாற்றப்பட்டது/i)).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "हिन्दी" }));
    await waitFor(() => expect(screen.getByText(/भाषा हिंदी में बदल दी गई है/i)).toBeInTheDocument());

    // Start intake -> shows structured DPDP identity step
    fireEvent.click(screen.getByRole("button", { name: "आवेदन करें" }));
    await waitFor(() => expect(turnSpy).toHaveBeenCalledTimes(3));
    expect(screen.getByLabelText("Full Name")).toBeInTheDocument();
  });

  it("renders ChatbotInboxPage handoffs, sends recruiter reply, and dispatches WhatsApp", async () => {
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
        permissions: { "candidates.read": "own", "candidates.update": "own" },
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

    const sampleSession: api.ChatbotSessionRecord = {
      id: "sess-handoff-1",
      company_slug: "acme-staffing-synth",
      company_name: "Acme Staffing Demo (Synthetic)",
      job_id: null,
      job_slug: "",
      job_title: "Senior Python Engineer",
      candidate_id: null,
      application_id: null,
      channel: "whatsapp",
      language: "ta",
      identity_verified: true,
      state: "handoff",
      collected_data_json: {
        full_name: "Kavitha Synth",
        role: "Python Engineer",
        education: "B.Tech",
        expected_salary_inr: 1500000,
        notice_period_days: 30,
        availability: "Weekdays 10 AM IST",
      },
      preferred_slot_note: "Weekdays 10 AM IST",
      handoff_requested: true,
      handoff_reason: "Question about interview schedule",
      handoff_resolved: false,
      messages: [
        {
          id: "m-10",
          sender: "candidate",
          language: "ta",
          intent: "handoff",
          text: "Question about interview schedule",
          created_at: "2026-11-28T00:00:00Z",
        },
      ],
      created_at: "2026-11-28T00:00:00Z",
      updated_at: "2026-11-28T00:00:00Z",
    };

    vi.spyOn(api, "fetchStaffChatbotSessionsApi").mockResolvedValue([sampleSession]);
    vi.spyOn(api, "fetchDispatchLogsApi").mockResolvedValue([
      {
        id: "log-1",
        channel: "whatsapp",
        recipient_masked: "+91******0107",
        template_code: "greeting",
        mode: "mock",
        status: "sent",
        error_message: "",
        created_at: "2026-11-28T00:00:00Z",
      },
    ]);
    const replySpy = vi.spyOn(api, "replyStaffChatbotSessionApi").mockResolvedValue({
      ...sampleSession,
      handoff_resolved: true,
      state: "completed",
      messages: [
        ...sampleSession.messages,
        {
          id: "m-11",
          sender: "recruiter",
          language: "ta",
          intent: "recruiter_reply",
          text: "We will connect tomorrow at 11 AM IST.",
          created_at: "2026-11-28T00:01:00Z",
        },
      ],
    });
    const waSpy = vi.spyOn(api, "dispatchWhatsAppMessageApi").mockResolvedValue({
      id: "log-2",
      channel: "whatsapp",
      recipient_masked: "+91******1234",
      template_code: "greeting",
      mode: "mock",
      status: "sent",
      error_message: "",
      created_at: "2026-11-28T00:02:00Z",
    });

    render(
      <MemoryRouter>
        <ChatbotInboxPage />
      </MemoryRouter>
    );

    await waitFor(() => expect(screen.getByText("Kavitha Synth")).toBeInTheDocument());
    expect(screen.getByText("Pending Recruiter Handoff")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Recruiter Reply"), {
      target: { value: "We will connect tomorrow at 11 AM IST." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send Reply" }));
    await waitFor(() => expect(replySpy).toHaveBeenCalledTimes(1));

    fireEvent.change(screen.getByLabelText(/Recipient Indian Mobile/i), {
      target: { value: "9000011234" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send WhatsApp Message" }));
    await waitFor(() => expect(waSpy).toHaveBeenCalledTimes(1));
  });
});
