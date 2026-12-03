import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/lib/api";
import * as AuthModule from "@/lib/auth";
import { AnalyticsPage } from "@/pages/AnalyticsPage";
import { CandidatePortalPage } from "@/pages/CandidatePortalPage";
import { PrivacyGovernancePage } from "@/pages/PrivacyGovernancePage";

function buildAuthStub(
  portalType: "staff" | "candidate" | "client",
  roles: string[],
  permissions: Record<string, "all" | "team" | "own" | "assigned">
) {
  return {
    user: {
      id: "u-phase10",
      email: "user@acme.example.test",
      full_name: "Synth Phase 10 User",
      portal_type: portalType,
      department: "Analytics",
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
    logout: vi.fn().mockResolvedValue(undefined),
    refreshUser: vi.fn(),
  };
}

const sampleDashboard: api.AnalyticsDashboardResponse = {
  company_id: "c1",
  company_name: "Acme Staffing Demo (Synthetic)",
  scope: "all",
  filters: {},
  generated_at: "2026-12-01T10:00:00Z",
  kpis: {
    open_jobs: 4,
    applications_today: 2,
    applications_this_week: 9,
    total_applications: 24,
    shortlisted_count: 10,
    shortlist_rate_pct: 41.7,
    aptitude_completed_count: 8,
    aptitude_pass_rate_pct: 75.0,
    interviews_today: 2,
    integrity_flags_pending_review: 1,
  },
  avg_scores_per_round: {
    screening_avg: 74.5,
    aptitude_avg: 71.2,
    round1_avg: 78.0,
    round2_avg: 80.5,
    hire_confidence_avg: 82.0,
  },
  offers: {
    sent_total: 4,
    sent: 1,
    accepted: 3,
    declined: 0,
    expired: 0,
    pending_approval: 1,
  },
  joinings: {
    joined: 2,
    not_joined: 0,
    pending: 1,
  },
  time_to_hire: {
    avg_days: 14.5,
    min_days: 9,
    max_days: 21,
    forecast_days: 15,
    dropoff_risk_count: 2,
  },
  cost_per_hire: {
    ledger_cost_inr: 25000,
    source_cost_inr: 15000,
    total_direct_cost_inr: 40000,
    total_ai_cost_inr: 1200,
    combined_cost_inr: 41200,
    joined_count: 2,
    cost_per_hire_inr: 20600,
    formula: "(RecruitmentCost + JobSource spend + AI compute) / Joined hires",
  },
  funnel: [
    { stage: "applied", label: "Applied", count: 24 },
    { stage: "shortlisted", label: "Shortlisted", count: 10 },
    { stage: "joined", label: "Joined", count: 2 },
  ],
  side_statuses: [
    { stage: "rejected", label: "Rejected", count: 3 },
    { stage: "under_integrity_review", label: "Under Integrity Review", count: 1 },
  ],
  top_sources: [
    {
      source_code: "career_page",
      source_name: "Career Page",
      applications: 14,
      shortlisted: 7,
      joined: 2,
      conversion_rate_pct: 14.3,
    },
  ],
  recruiter_performance: [
    {
      recruiter_id: "rec-1",
      recruiter_name: "Riya Recruiter Synth",
      open_jobs: 3,
      applications_handled: 18,
      shortlisted: 8,
      offers_sent: 3,
      joined: 2,
    },
  ],
};

const sampleCosts: api.RecruitmentCostRecord[] = [
  {
    id: "cost-1",
    job_id: "job-1",
    job_title: "Senior Python Engineer",
    source_code: "naukri",
    category: "job_board",
    description: "Naukri Hot Vacancy Campaign",
    amount_inr: 25000,
    incurred_on: "2026-12-01",
    recorded_by_name: "HR Manager Synth",
    created_at: "2026-12-01T08:00:00Z",
  },
];

describe("Phase 10 Analytics, Exports & DPDP Privacy Governance", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    if (!globalThis.ResizeObserver) {
      globalThis.ResizeObserver = class ResizeObserver {
        observe() {}
        unobserve() {}
        disconnect() {}
      };
    }
    if (!window.matchMedia) {
      window.matchMedia = vi.fn().mockImplementation((query: string) => ({
        matches: true,
        media: query,
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn(),
      }));
    }
    if (!URL.createObjectURL) {
      URL.createObjectURL = vi.fn(() => "blob:synth-url");
    } else {
      vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:synth-url");
    }
    if (!URL.revokeObjectURL) {
      URL.revokeObjectURL = vi.fn();
    } else {
      vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    }
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  it("renders read-only Management analytics without cost entry or digest mutation buttons", async () => {
    vi.spyOn(AuthModule, "useAuth").mockReturnValue(
      buildAuthStub("staff", ["Management"], {
        "dashboards.read": "all",
        "dashboards.export": "all",
      })
    );
    const dashSpy = vi.spyOn(api, "fetchAnalyticsDashboardApi").mockResolvedValue(sampleDashboard);
    vi.spyOn(api, "fetchSupersetEmbedApi").mockResolvedValue({
      mode: "mock",
      configured_mode: "mock",
      superset_url: "http://127.0.0.1:8088",
      dashboard_id: "crm-executive-analytics",
      guest_token: null,
      refresh_interval_seconds: 300,
      sql_lab_enabled: false,
      data_upload_enabled: false,
      read_only_db_role: "crm_report",
      rls_enforced: true,
      rls_clauses: [{ clause: "company_id = 'c1'" }],
      locked_filters: { company_id: "c1", scope: "all" },
      reporting_views: ["v_report_job_funnel", "v_report_round_scores"],
      notes: "Mock BI preview.",
    });
    vi.spyOn(api, "fetchRecruitmentCostsApi").mockResolvedValue(sampleCosts);
    vi.spyOn(api, "fetchJobsApi").mockResolvedValue([]);
    vi.spyOn(api, "fetchJobSourcesApi").mockResolvedValue([]);
    const reconcileSpy = vi.spyOn(api, "reconcileAnalyticsApi").mockResolvedValue({
      company_id: "c1",
      scope: "all",
      database_vendor: "postgresql",
      is_reconciled: true,
      checked_at: "2026-12-01T10:05:00Z",
      checks: [
        { metric: "open_jobs", dashboard_value: 4, source_value: 4, matched: true },
        { metric: "joined_count", dashboard_value: 2, source_value: 2, matched: true },
      ],
    });
    const exportSpy = vi
      .spyOn(api, "exportAnalyticsReportApi")
      .mockResolvedValue(new Blob(["xlsx-bytes"]));

    render(
      <MemoryRouter>
        <AnalyticsPage />
      </MemoryRouter>
    );

    expect(await screen.findByText(/Analytics, KPIs & Cost Reports/i)).toBeInTheDocument();
    expect(await screen.findByText(/Apache Superset Live BI/i)).toBeInTheDocument();
    expect(screen.getByText(/SQL Lab: Disabled \(No-Code Analysts\)/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Agency Client/i)).toBeInTheDocument();
    expect(screen.getByText(/Naukri Hot Vacancy Campaign/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Add Expense/i })).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Send Daily Management Summary/i })
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Run SQL Reconciliation/i }));
    expect(await screen.findByText(/Reconciled \(100% Match\)/i)).toBeInTheDocument();
    expect(reconcileSpy).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: /Export Excel/i }));
    await waitFor(() => {
      expect(exportSpy).toHaveBeenCalledWith("xlsx", {});
    });

    fireEvent.click(screen.getByRole("button", { name: /Export PDF/i }));
    await waitFor(() => {
      expect(exportSpy).toHaveBeenCalledWith("pdf", {});
    });

    fireEvent.change(screen.getByLabelText(/Date From/i), { target: { value: "2026-11-01" } });
    fireEvent.click(screen.getByRole("button", { name: /Apply Filters/i }));
    await waitFor(() => {
      expect(dashSpy).toHaveBeenLastCalledWith({ date_from: "2026-11-01" });
    });
  });

  it("lets HR Manager add recruitment expenses and trigger Daily Management digest", async () => {
    vi.spyOn(AuthModule, "useAuth").mockReturnValue(
      buildAuthStub("staff", ["HR Manager"], {
        "dashboards.read": "all",
        "dashboards.export": "all",
        "offers.create": "all",
        "offers.approve": "all",
        "users_roles_settings.read": "all",
      })
    );
    vi.spyOn(api, "fetchAnalyticsDashboardApi").mockResolvedValue(sampleDashboard);
    vi.spyOn(api, "fetchSupersetEmbedApi").mockResolvedValue({
      mode: "mock",
      configured_mode: "mock",
      superset_url: "http://127.0.0.1:8088",
      dashboard_id: "crm-executive-analytics",
      guest_token: null,
      refresh_interval_seconds: 300,
      sql_lab_enabled: false,
      data_upload_enabled: false,
      read_only_db_role: "crm_report",
      rls_enforced: true,
      rls_clauses: [{ clause: "company_id = 'c1'" }],
      locked_filters: { company_id: "c1", scope: "all" },
      reporting_views: ["v_report_job_funnel"],
      notes: "Mock BI preview.",
    });
    vi.spyOn(api, "fetchRecruitmentCostsApi").mockResolvedValue(sampleCosts);
    vi.spyOn(api, "fetchJobsApi").mockResolvedValue([]);
    vi.spyOn(api, "fetchJobSourcesApi").mockResolvedValue([]);
    vi.spyOn(api, "fetchUsersApi").mockResolvedValue([]);
    const createCostSpy = vi.spyOn(api, "createRecruitmentCostApi").mockResolvedValue({
      ...sampleCosts[0],
      id: "cost-2",
      description: "LinkedIn Executive Sponsored Ad",
      amount_inr: 12000,
    });
    const digestSpy = vi.spyOn(api, "triggerDailyManagementSummaryApi").mockResolvedValue({
      company_id: "c1",
      sent_count: 2,
      date: "2026-12-01",
    });

    render(
      <MemoryRouter>
        <AnalyticsPage />
      </MemoryRouter>
    );

    expect(await screen.findByRole("button", { name: /Add Expense/i })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/Expense Description/i), {
      target: { value: "LinkedIn Executive Sponsored Ad" },
    });
    fireEvent.change(screen.getByLabelText(/Amount \(INR\)/i), {
      target: { value: "12000" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Add Expense/i }));

    await waitFor(() => {
      expect(createCostSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          category: "job_board",
          description: "LinkedIn Executive Sponsored Ad",
          amount_inr: 12000,
        })
      );
    });

    fireEvent.click(screen.getByRole("button", { name: /Send Daily Management Summary/i }));
    await waitFor(() => {
      expect(digestSpy).toHaveBeenCalledTimes(1);
    });
    expect(await screen.findByText(/Daily Management KPI digest/i)).toBeInTheDocument();
  });

  it("renders PrivacyGovernancePage retention runs & triggers purge", async () => {
    vi.spyOn(AuthModule, "useAuth").mockReturnValue(
      buildAuthStub("staff", ["Admin"], {
        "users_roles_settings.read": "all",
        "users_roles_settings.update": "all",
      })
    );
    vi.spyOn(api, "fetchPrivacyStatusApi").mockResolvedValue({
      recording_retention_days: 90,
      retention_runs: [
        {
          id: "run-1",
          retention_days_used: 90,
          recordings_purged: 1,
          proctoring_clips_purged: 2,
          id_photos_purged: 1,
          bytes_freed: 4096,
          notes: "Scheduled cleanup",
          triggered_by_name: "Admin Synth",
          created_at: "2026-12-01T09:00:00Z",
        },
      ],
      deletion_requests: [
        {
          id: "del-1",
          candidate_id_ref: "CAND-991",
          candidate_email_hash: "8f3c1234567890abcdef8f3c12345678",
          reason: "Candidate requested DPDP erasure",
          status: "completed",
          files_removed_count: 3,
          completed_at: "2026-12-01T09:30:00Z",
        },
      ],
    });
    const purgeSpy = vi.spyOn(api, "triggerRetentionPurgeApi").mockResolvedValue({
      id: "run-2",
      retention_days_used: 90,
      recordings_purged: 2,
      proctoring_clips_purged: 1,
      id_photos_purged: 0,
      bytes_freed: 2048,
      notes: "Manual cleanup",
      triggered_by_name: "Admin Synth",
      created_at: "2026-12-01T10:15:00Z",
    });

    render(
      <MemoryRouter>
        <PrivacyGovernancePage />
      </MemoryRouter>
    );

    expect(await screen.findByText("90 Days")).toBeInTheDocument();
    expect(screen.getByText(/8f3c1234567890abcdef/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Run Retention Media Purge/i }));
    await waitFor(() => {
      expect(purgeSpy).toHaveBeenCalledTimes(1);
    });
    expect(await screen.findByText(/2 recordings, 1 proctoring clips/i)).toBeInTheDocument();
  });

  it("supports Candidate self-service DPDP JSON export and validated erasure request", async () => {
    const authStub = buildAuthStub("candidate", ["Candidate"], {});
    vi.spyOn(AuthModule, "useAuth").mockReturnValue(authStub);
    vi.spyOn(api, "fetchCandidatePortalSummaryApi").mockResolvedValue({
      portal_scope: "candidate",
      user: authStub.user,
      company: authStub.user.company!,
      consents: [],
      phase_note: "Phase 10",
    });
    vi.spyOn(api, "fetchCandidatePortalApplicationsApi").mockResolvedValue([]);
    vi.spyOn(api, "fetchCandidateAptitudeAttemptsApi").mockResolvedValue([]);
    vi.spyOn(api, "fetchCandidateInterviewsApi").mockResolvedValue({
      interviews: [],
      available_slots: [],
    });
    vi.spyOn(api, "fetchCandidateAssessmentsApi").mockResolvedValue([]);
    vi.spyOn(api, "fetchCandidateOffersApi").mockResolvedValue([]);
    vi.spyOn(api, "fetchCandidateOnboardingApi").mockResolvedValue([]);
    vi.spyOn(api, "fetchPasskeysApi").mockResolvedValue([]);

    const exportSpy = vi
      .spyOn(api, "downloadCandidateDpdpExportApi")
      .mockResolvedValue(new Blob(['{"schema_version":"1.0"}']));
    const deleteSpy = vi.spyOn(api, "requestCandidateDpdpDeletionApi").mockResolvedValue({
      id: "del-cand-1",
      candidate_id_ref: "cand-1",
      candidate_email_hash: "abc123hash",
      reason: "Personal erasure request under DPDP",
      status: "completed",
      files_removed_count: 1,
      completed_at: "2026-12-01T10:20:00Z",
    });

    render(
      <MemoryRouter>
        <CandidatePortalPage />
      </MemoryRouter>
    );

    expect(
      await screen.findByRole("button", { name: /Download My Personal Data \(JSON\)/i })
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Download My Personal Data \(JSON\)/i }));
    await waitFor(() => {
      expect(exportSpy).toHaveBeenCalledTimes(1);
    });
    expect(
      await screen.findByText(/Downloaded your personal DPDP data export \(JSON\)/i)
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Request Account & Data Deletion/i }));
    fireEvent.click(screen.getByRole("button", { name: /Confirm & Delete My Data/i }));
    expect(
      await screen.findByText(/Confirm permanent deletion and provide a written reason/i)
    ).toBeInTheDocument();
    expect(deleteSpy).not.toHaveBeenCalled();

    fireEvent.click(
      screen.getByLabelText(/I confirm permanent anonymization and deletion/i)
    );
    fireEvent.change(screen.getByLabelText(/Written Reason/i), {
      target: { value: "Personal erasure request under DPDP" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Confirm & Delete My Data/i }));

    await waitFor(() => {
      expect(deleteSpy).toHaveBeenCalledWith({
        confirm: true,
        reason: "Personal erasure request under DPDP",
      });
    });
    await waitFor(() => {
      expect(authStub.logout).toHaveBeenCalledTimes(1);
    });
  });
});
