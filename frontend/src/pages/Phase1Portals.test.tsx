import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import * as api from "@/lib/api";
import { AuthProvider } from "@/lib/auth";
import { PortalHubPage } from "@/pages/PortalHubPage";
import { SettingsPage } from "@/pages/SettingsPage";

describe("Phase 1 Portals and Settings", () => {
  it("renders three distinct portal links on PortalHubPage", () => {
    render(
      <MemoryRouter>
        <PortalHubPage />
      </MemoryRouter>
    );
    expect(screen.getByText("Staff CRM Workspace")).toBeInTheDocument();
    expect(screen.getByText("Client Review Portal")).toBeInTheDocument();
    expect(screen.getByText("Candidate Portal")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Staff Sign In" })).toHaveAttribute("href", "/login");
    expect(screen.getByRole("link", { name: "Client OTP Login" })).toHaveAttribute(
      "href",
      "/client/login"
    );
    expect(screen.getByRole("link", { name: "Candidate OTP Login" })).toHaveAttribute(
      "href",
      "/candidate/login"
    );
  });

  it("loads company settings and screening weights in SettingsPage", async () => {
    vi.spyOn(api, "fetchCompanyDetailApi").mockResolvedValueOnce({
      id: "comp-1",
      name: "Acme Staffing Demo (Synthetic)",
      slug: "acme-staffing-synth",
      company_type: "agency",
      subscription_plan: "enterprise",
      subscription_status: "active",
      marketplace_subscription_id: null,
      is_active: true,
      created_at: "2026-11-27T00:00:00Z",
      settings: {
        timezone: "Asia/Kolkata",
        blind_screening_default: false,
        recording_retention_days: 90,
        offer_validity_days: 7,
        proctoring_strike_action: "freeze",
        screening_weights_json: {
          skills: 40,
          experience: 25,
          projects: 15,
          qualification: 10,
          other_requirements: 10,
        },
      },
    });

    render(
      <AuthProvider>
        <MemoryRouter>
          <SettingsPage />
        </MemoryRouter>
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByDisplayValue("Acme Staffing Demo (Synthetic)")).toBeInTheDocument();
    });
    expect(screen.getByText("Total: 100%")).toBeInTheDocument();
  });
});
