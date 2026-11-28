import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import * as api from "@/lib/api";
import { AuthProvider } from "@/lib/auth";
import { ApplicationsPage } from "@/pages/ApplicationsPage";
import { CareerJobDetailPage } from "@/pages/CareerJobDetailPage";
import { JobsPage } from "@/pages/JobsPage";

describe("Phase 2 M2 Jobs, Career Applications & Duplicate UI", () => {
  it("renders JobsPage with INR CTC and job status badge", async () => {
    vi.spyOn(api, "fetchJobsApi").mockResolvedValueOnce([
      {
        id: "job-1",
        title: "Staff ML Platform Engineer",
        slug: "staff-ml-platform-engineer",
        department: "AI Engineering",
        description: "Build AI pipelines.",
        skills_json: ["Python", "Django"],
        min_experience_years: 3,
        max_experience_years: 7,
        qualification: "B.Tech",
        salary_min_inr: 1500000,
        salary_max_inr: 2400000,
        location: "Bengaluru",
        openings_count: 2,
        is_agency_job: false,
        blind_screening_enabled: false,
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
        approved_by_email: "hrmanager@acme.example.test",
        approved_at: "2026-11-28T00:00:00Z",
        published_at: "2026-11-28T00:00:00Z",
        applications_count: 4,
        rounds: [],
        status_history: [],
        created_at: "2026-11-28T00:00:00Z",
        updated_at: "2026-11-28T00:00:00Z",
      },
    ]);

    render(
      <AuthProvider>
        <MemoryRouter>
          <JobsPage />
        </MemoryRouter>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Staff ML Platform Engineer")).toBeInTheDocument();
    });
    expect(screen.getByText(/INR 15,00,000 - 24,00,000/)).toBeInTheDocument();
    expect(screen.getByText(/Manage & Applications \(4\)/)).toBeInTheDocument();
  });

  it("blocks public application submission on CareerJobDetailPage without DPDP consent", async () => {
    vi.spyOn(api, "fetchPublicCareerJobDetailApi").mockResolvedValueOnce({
      id: "job-pub-1",
      title: "Frontend React Specialist",
      slug: "frontend-react-specialist",
      department: "Product",
      description: "React + Tailwind CSS interfaces.",
      skills_json: ["React", "TypeScript"],
      min_experience_years: 2,
      max_experience_years: 5,
      qualification: "B.Tech",
      salary_min_inr: 1000000,
      salary_max_inr: 1800000,
      location: "Chennai",
      openings_count: 1,
      published_at: "2026-11-28T00:00:00Z",
      company_name: "Acme Staffing Demo",
      company_slug: "acme-staffing-synth",
      rounds: [
        {
          id: "r1",
          round_number: 1,
          round_type: "screening",
          name: "AI Resume Screening",
          pass_mark: 60,
          duration_minutes: 0,
          is_required: true,
        },
      ],
    });
    const applySpy = vi.spyOn(api, "applyPublicCareerJobApi");

    render(
      <MemoryRouter initialEntries={["/careers/acme-staffing-synth/jobs/frontend-react-specialist"]}>
        <Routes>
          <Route
            path="/careers/:companySlug/jobs/:jobSlug"
            element={<CareerJobDetailPage />}
          />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("Frontend React Specialist")).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText("Full Name"), { target: { value: "Synth Candidate" } });
    fireEvent.change(screen.getByLabelText("Email Address"), {
      target: { value: "synth@example.test" },
    });
    fireEvent.change(screen.getByLabelText(/Indian Mobile/i), { target: { value: "9876543210" } });
    fireEvent.click(screen.getByRole("button", { name: "Submit Application" }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/DPDP data processing consent/i);
    });
    expect(applySpy).not.toHaveBeenCalled();
  });

  it("displays duplicate-linked badge and reason in ApplicationsPage", async () => {
    vi.spyOn(api, "fetchCompanyApplicationsApi").mockResolvedValueOnce([
      {
        id: "app-1",
        job_id: "job-1",
        job_title: "Backend Python Engineer",
        job_slug: "backend-python-engineer",
        candidate_id: "cand-1",
        candidate_name: "Ananya Synth",
        candidate_email: "ananya@synth.invalid",
        candidate_phone_masked: "+91******9887",
        source_code: "career_page",
        status: "applied",
        duplicate_detected: true,
        duplicate_match_reason: "Linked to existing candidate via phone",
        referral_name: "",
        notes: "",
        has_cv: true,
        cv_original_filename: "ananya.pdf",
        cv_size_bytes: 1024,
        consent_accepted: true,
        status_history: [],
        created_at: "2026-11-28T00:00:00Z",
        updated_at: "2026-11-28T00:00:00Z",
      },
    ]);
    vi.spyOn(api, "fetchCandidatesListApi").mockResolvedValueOnce([]);

    render(
      <AuthProvider>
        <MemoryRouter>
          <ApplicationsPage />
        </MemoryRouter>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Duplicate Linked")).toBeInTheDocument();
    });
    expect(screen.getByText(/Linked to existing candidate via phone/)).toBeInTheDocument();
  });
});
