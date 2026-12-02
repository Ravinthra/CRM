import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/lib/api";
import * as AuthModule from "@/lib/auth";
import { CandidateOfferPage } from "@/pages/CandidateOfferPage";
import { OffersPage } from "@/pages/OffersPage";
import { OnboardingPage } from "@/pages/OnboardingPage";

const startAuthenticationMock = vi.fn().mockResolvedValue({
  id: "cred-1",
  rawId: "Y3JlZC0x",
  type: "public-key",
  response: {
    clientDataJSON: "e30",
    authenticatorData: "auth",
    signature: "sig",
  },
});

vi.mock("@simplewebauthn/browser", async () => {
  const actual = await vi.importActual<typeof import("@simplewebauthn/browser")>(
    "@simplewebauthn/browser"
  );
  return {
    ...actual,
    startAuthentication: (...args: unknown[]) => startAuthenticationMock(...args),
  };
});

function buildAuthStub(
  portalType: "staff" | "candidate" | "client",
  roles: string[],
  permissions: Record<string, "all" | "team" | "own" | "assigned">
) {
  return {
    user: {
      id: "u-phase9",
      email: "user@acme.example.test",
      full_name: "Synth Phase 9 User",
      portal_type: portalType,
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

const sampleOfferStaff: api.OfferLetterStaffRecord = {
  id: "off-1",
  application_id: "app-1",
  application_status: "selected",
  candidate_id: "cand-1",
  candidate_name: "Kavya Offer Synth",
  candidate_email: "kavya@example.test",
  job_id: "job-1",
  job_title: "Senior Python Engineer",
  template_id: "tpl-1",
  status: "pending_approval",
  designation: "Senior Python Engineer",
  work_location: "Bengaluru",
  joining_date: "2026-12-22",
  probation_months: 6,
  validity_days: 7,
  expires_at: null,
  annual_ctc_inr: 2400000,
  ctc_breakup: {
    basic_salary_inr: 960000,
    hra_inr: 480000,
    employer_pf_inr: 144000,
    performance_bonus_inr: 240000,
    special_allowance_inr: 576000,
  },
  terms_and_conditions: "Probation 6 months.",
  rendered_html: "<html><body><p>Offer Letter HTML</p></body></html>",
  pdf_render_mode: "mock",
  has_pdf: false,
  created_by_name: "Meera Synth",
  approved_by_name: "",
  approved_at: null,
  sent_at: null,
  day5_reminder_sent_at: null,
  responded_at: null,
  accepted_at: null,
  accepted_ip: null,
  decline_reason: "",
  created_at: "2026-12-01T08:00:00Z",
};

const sampleDocs: api.OnboardingDocumentRecord[] = [
  {
    id: "doc-1",
    offer_id: "off-1",
    application_id: "app-1",
    doc_type: "id_proof",
    doc_type_label: "Government ID Proof",
    original_filename: "pan-card.pdf",
    content_type: "application/pdf",
    size_bytes: 2048,
    storage_mode: "local",
    masked_reference: "******234F",
    status: "uploaded",
    verification_reason: "",
    verified_by_name: "",
    verified_at: null,
    uploaded_at: "2026-12-01T09:00:00Z",
    reupload_count: 0,
    has_file: true,
  },
  {
    id: "doc-2",
    offer_id: "off-1",
    application_id: "app-1",
    doc_type: "bank_details",
    doc_type_label: "Bank Account & Cancelled Cheque",
    original_filename: "",
    content_type: "",
    size_bytes: 0,
    storage_mode: "local",
    masked_reference: "************6789",
    status: "pending_upload",
    verification_reason: "",
    verified_by_name: "",
    verified_at: null,
    uploaded_at: null,
    reupload_count: 0,
    has_file: false,
  },
];

const sampleOnboarding: api.OnboardingRecordItem = {
  id: "onb-1",
  application_id: "app-1",
  application_status: "offer_accepted",
  candidate_id: "cand-1",
  candidate_name: "Kavya Offer Synth",
  candidate_email: "kavya@example.test",
  job_id: "job-1",
  job_title: "Senior Python Engineer",
  offer_id: "off-1",
  designation: "Senior Python Engineer",
  expected_joining_date: "2026-12-22",
  joining_status: "pending",
  reminder_count: 0,
  last_reminder_at: null,
  joined_at: null,
  notes: "",
  confirmed_by_name: "",
  next_best_candidate_id: null,
  documents: sampleDocs,
  created_at: "2026-12-01T08:30:00Z",
};

describe("Phase 9 Offers & Onboarding UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  it("enforces RBAC controls on OffersPage between Recruiter and HR Manager", async () => {
    vi.spyOn(api, "fetchOfferTemplatesApi").mockResolvedValue([
      {
        id: "tpl-1",
        name: "Standard India Offer",
        designation: "Engineering",
        html_body: "<p>Hello</p>",
        terms_and_conditions: "Standard",
        default_probation_months: 6,
        is_default: true,
        is_active: true,
        created_by_name: "System",
        created_at: "2026-12-01T08:00:00Z",
      },
    ]);
    vi.spyOn(api, "fetchOffersApi").mockResolvedValue([sampleOfferStaff]);
    vi.spyOn(api, "fetchCompanyApplicationsApi").mockResolvedValue([]);

    // Recruiter cannot approve or edit draft updates
    vi.spyOn(AuthModule, "useAuth").mockReturnValue(
      buildAuthStub("staff", ["Recruiter"], { "offers.create": "own", "candidates.read": "own" })
    );

    const { unmount } = render(
      <MemoryRouter>
        <OffersPage />
      </MemoryRouter>
    );

    expect(await screen.findByText(/Kavya Offer Synth — Senior Python Engineer/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Approve & Send Offer/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /Run Day-5 \/ Expiry Sweep/i })).toBeNull();
    unmount();

    // HR Manager sees Approval & Expiry Sweep actions and invokes approveOfferApi
    const approveSpy = vi.spyOn(api, "approveOfferApi").mockResolvedValue({
      ...sampleOfferStaff,
      status: "sent",
      has_pdf: true,
    });
    vi.spyOn(AuthModule, "useAuth").mockReturnValue(
      buildAuthStub("staff", ["HR Manager"], {
        "offers.create": "all",
        "offers.read": "all",
        "offers.update": "all",
        "offers.approve": "all",
        "candidates.read": "all",
      })
    );

    render(
      <MemoryRouter>
        <OffersPage />
      </MemoryRouter>
    );

    const approveBtn = await screen.findByRole("button", { name: /Approve & Send Offer/i });
    fireEvent.click(approveBtn);
    await waitFor(() => expect(approveSpy).toHaveBeenCalledWith("off-1", true));
    expect(await screen.findByText(/dispatched to Candidate Portal/i)).toBeInTheDocument();
  });

  it("requires written reason on document rejection and loads replacements on Not Joined", async () => {
    vi.spyOn(api, "fetchOnboardingQueueApi").mockResolvedValue([sampleOnboarding]);
    const reviewSpy = vi.spyOn(api, "reviewOnboardingDocApi").mockResolvedValue({
      ...sampleDocs[0],
      status: "rejected",
      verification_reason: "Blur ID corner",
    });
    const joiningSpy = vi.spyOn(api, "confirmJoiningApi").mockResolvedValue({
      onboarding: { ...sampleOnboarding, joining_status: "not_joined" },
      next_candidates: [
        {
          application_id: "app-2",
          candidate_id: "cand-2",
          candidate_name: "Backup Dev Synth",
          status: "selected",
          score: 86,
          reason: "Strong hire recommendation",
        },
      ],
    });
    vi.spyOn(AuthModule, "useAuth").mockReturnValue(
      buildAuthStub("staff", ["HR Manager"], {
        "onboarding.read": "all",
        "onboarding.update": "all",
        "onboarding.approve": "all",
      })
    );

    render(
      <MemoryRouter>
        <OnboardingPage />
      </MemoryRouter>
    );

    expect(await screen.findByText(/Government ID Proof/i)).toBeInTheDocument();
    expect(screen.getByText(/\*\*\*\*\*\*\*\*\*\*\*\*6789/i)).toBeInTheDocument();

    // Reject without reason displays validation alert without API call
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    expect(await screen.findByText(/Written rejection reason is mandatory/i)).toBeInTheDocument();
    expect(reviewSpy).not.toHaveBeenCalled();

    // Provide reason then Reject calls API
    fireEvent.change(
      screen.getByLabelText(/Verification or rejection reason for Government ID Proof/i),
      { target: { value: "Blur ID corner" } }
    );
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    await waitFor(() =>
      expect(reviewSpy).toHaveBeenCalledWith("doc-1", {
        decision: "rejected",
        reason: "Blur ID corner",
      })
    );

    // Mark Not Joined triggers replacement suggestion panel
    fireEvent.click(screen.getByRole("button", { name: /Mark Not Joined/i }));
    await waitFor(() =>
      expect(joiningSpy).toHaveBeenCalledWith("onb-1", {
        joining_status: "not_joined",
        notes: "",
      })
    );
    expect(await screen.findByText(/Backup Dev Synth/i)).toBeInTheDocument();
  });

  it("allows candidate Passkey offer acceptance and onboarding document upload", async () => {
    vi.spyOn(api, "fetchCandidateOffersApi").mockResolvedValue([
      {
        id: "off-1",
        company_name: "Acme Staffing Demo (Synthetic)",
        application_id: "app-1",
        job_title: "Senior Python Engineer",
        status: "sent",
        designation: "Senior Python Engineer",
        work_location: "Bengaluru",
        joining_date: "2026-12-22",
        probation_months: 6,
        validity_days: 7,
        expires_at: null,
        annual_ctc_inr: 2400000,
        ctc_breakup: { basic_salary_inr: 960000, hra_inr: 480000 },
        terms_and_conditions: "Probation 6 months.",
        rendered_html: "<p>Offer</p>",
        has_pdf: true,
        sent_at: "2026-12-01T08:00:00Z",
        responded_at: null,
        accepted_at: null,
        decline_reason: "",
        created_at: "2026-12-01T08:00:00Z",
      },
    ]);
    vi.spyOn(api, "fetchCandidateOnboardingApi").mockResolvedValue([sampleOnboarding]);
    vi.spyOn(api, "fetchPasskeysApi").mockResolvedValue([
      {
        id: "pk-1",
        device_label: "Work Laptop Passkey",
        transports_json: ["internal"],
        last_used_at: null,
        created_at: "2026-12-01T08:00:00Z",
      },
    ]);
    const passkeyOptsSpy = vi.spyOn(api, "beginCandidateOfferPasskeyApi").mockResolvedValue({
      challenge_id: "chal-1",
      options: {
        challenge: "Y2hhbGxlbmdl",
        rpId: "localhost",
        timeout: 60000,
      },
    });
    const respondSpy = vi.spyOn(api, "respondCandidateOfferApi").mockResolvedValue({
      offer: {
        id: "off-1",
        company_name: "Acme Staffing Demo (Synthetic)",
        application_id: "app-1",
        job_title: "Senior Python Engineer",
        status: "accepted",
        designation: "Senior Python Engineer",
        work_location: "Bengaluru",
        joining_date: "2026-12-22",
        probation_months: 6,
        validity_days: 7,
        expires_at: null,
        annual_ctc_inr: 2400000,
        ctc_breakup: { basic_salary_inr: 960000, hra_inr: 480000 },
        terms_and_conditions: "Probation 6 months.",
        rendered_html: "<p>Offer</p>",
        has_pdf: true,
        sent_at: "2026-12-01T08:00:00Z",
        responded_at: "2026-12-01T08:10:00Z",
        accepted_at: "2026-12-01T08:10:00Z",
        accepted_device: "Chrome on Windows",
        decline_reason: "",
        created_at: "2026-12-01T08:00:00Z",
      },
      next_candidates_count: 0,
    });
    const uploadSpy = vi.spyOn(api, "uploadCandidateOnboardingDocApi").mockResolvedValue({
      ...sampleDocs[1],
      status: "uploaded",
      original_filename: "cheque.pdf",
      has_file: true,
    });

    vi.spyOn(AuthModule, "useAuth").mockReturnValue(
      buildAuthStub("candidate", ["Candidate"], {})
    );

    render(
      <MemoryRouter>
        <CandidateOfferPage />
      </MemoryRouter>
    );

    expect(await screen.findByText(/Senior Python Engineer — Acme Staffing Demo/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Accept Offer with Passkey/i }));
    await waitFor(() => expect(passkeyOptsSpy).toHaveBeenCalledWith("off-1"));
    await waitFor(() =>
      expect(respondSpy).toHaveBeenCalledWith("off-1", {
        action: "accept",
        challenge_id: "chal-1",
        credential: expect.objectContaining({ id: "cred-1", type: "public-key" }),
      })
    );

    const fileInput = screen.getByLabelText(/Choose file for Bank Account & Cancelled Cheque/i);
    const pdfFile = new File(["%PDF-1.4\n%test"], "cheque.pdf", { type: "application/pdf" });
    fireEvent.change(fileInput, { target: { files: [pdfFile] } });
    const uploadButtons = screen.getAllByRole("button", { name: /Upload Document/i });
    fireEvent.click(uploadButtons[uploadButtons.length - 1]);
    await waitFor(() => expect(uploadSpy).toHaveBeenCalled());
  });
});
