import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import * as api from "@/lib/api";
import * as AuthModule from "@/lib/auth";
import { CandidateLoginPage } from "@/pages/CandidateLoginPage";
import { ClientLoginPage } from "@/pages/ClientLoginPage";
import { StaffLoginPage } from "@/pages/StaffLoginPage";
import { TemplatesPage } from "@/pages/TemplatesPage";
import { UsersPage } from "@/pages/UsersPage";

function buildAuthStub(overrides?: Partial<AuthModule.AuthContextValue>): AuthModule.AuthContextValue {
  return {
    user: null,
    loading: false,
    loginStaff: vi.fn().mockResolvedValue({ completed: true }),
    loginClient: vi.fn().mockResolvedValue({ completed: true }),
    registerCandidate: vi.fn().mockResolvedValue({
      id: "cand-u1",
      email: "cand@example.test",
      full_name: "Ananya Candidate",
      portal_type: "candidate",
      department: "",
      phone_masked: "+91******3210",
      is_active: true,
      company: null,
      roles: ["Candidate"],
      permissions: {},
    }),
    loginCandidate: vi.fn().mockResolvedValue({ completed: true }),
    completeSetupCode: vi.fn().mockResolvedValue({
      id: "u1",
      email: "user@example.test",
      full_name: "User",
      portal_type: "client",
      department: "",
      phone_masked: "",
      is_active: true,
      company: null,
      roles: [],
      permissions: {},
    }),
    loginWithPasskey: vi.fn().mockResolvedValue({
      id: "u1",
      email: "user@example.test",
      full_name: "User",
      portal_type: "staff",
      department: "",
      phone_masked: "",
      is_active: true,
      company: null,
      roles: [],
      permissions: {},
    }),
    loginWithTotp: vi.fn().mockResolvedValue({
      id: "u1",
      email: "user@example.test",
      full_name: "User",
      portal_type: "staff",
      department: "",
      phone_masked: "",
      is_active: true,
      company: null,
      roles: [],
      permissions: {},
    }),
    registerPasskeyForCurrentUser: vi.fn(),
    refreshUser: vi.fn(),
    logout: vi.fn(),
    hasPermission: () => true,
    ...overrides,
  };
}

describe("Phase 2 Password, Passkey, TOTP Backup & 24h Direct Setup Code Flows", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("StaffLoginPage supports Passkey, MFA TOTP challenge, and 24h Setup Code redemption", async () => {
    const loginStaff = vi.fn().mockResolvedValue({
      completed: false,
      mfaRequired: true,
      mfaToken: "mfa-tok-1",
      mfaMethods: ["passkey", "totp"],
    });
    const loginWithTotp = vi.fn().mockResolvedValue({ id: "u1" });
    const completeSetupCode = vi.fn().mockResolvedValue({ id: "u1" });

    vi.spyOn(AuthModule, "useAuth").mockReturnValue(
      buildAuthStub({ loginStaff, loginWithTotp, completeSetupCode })
    );

    render(
      <MemoryRouter>
        <StaffLoginPage />
      </MemoryRouter>
    );

    fireEvent.change(screen.getByLabelText("Work Email"), {
      target: { value: "admin@acme-staffing.example.test" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "StrongStaffPass#2026" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign In" }));

    expect(await screen.findByText(/Second-factor verification required/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Verify with Enrolled Passkey/i })).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Authenticator App 6-Digit Code"), {
      target: { value: "654321" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Verify Authenticator Code" }));
    await waitFor(() =>
      expect(loginWithTotp).toHaveBeenCalledWith(
        expect.objectContaining({
          mfa_token: "mfa-tok-1",
          portal_scope: "staff",
          code: "654321",
        })
      )
    );

    fireEvent.click(screen.getByRole("button", { name: /Setup Code \(24h\)/i }));
    fireEvent.change(screen.getByLabelText("Staff Email"), {
      target: { value: "newrec@acme.example.test" },
    });
    fireEvent.change(screen.getByLabelText("One-Time Setup Code"), {
      target: { value: "abcd-1234" },
    });
    fireEvent.change(screen.getByLabelText(/New Password/i), {
      target: { value: "FreshRecPass#2026" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Set Password & Enter CRM/i }));
    await waitFor(() =>
      expect(completeSetupCode).toHaveBeenCalledWith(
        expect.objectContaining({
          email: "newrec@acme.example.test",
          portal_scope: "staff",
          setup_code: "ABCD-1234",
        })
      )
    );
  });

  it("ClientLoginPage redeems direct 24h setup codes and never shows OTP inputs", async () => {
    const completeSetupCode = vi.fn().mockResolvedValue({ id: "u-client" });
    vi.spyOn(AuthModule, "useAuth").mockReturnValue(buildAuthStub({ completeSetupCode }));

    render(
      <MemoryRouter>
        <ClientLoginPage />
      </MemoryRouter>
    );

    expect(screen.queryByText(/Send 6-Digit OTP/i)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Setup Code (24h)" }));

    fireEvent.change(screen.getByLabelText("Client Email"), {
      target: { value: "client.owner@acme.example.test" },
    });
    fireEvent.change(screen.getByLabelText("24h Setup Code"), {
      target: { value: "WXYZ-7890" },
    });
    fireEvent.change(screen.getByLabelText(/Create Password/i), {
      target: { value: "ClientStrong#2026" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Set Password & Enter Client Portal/i }));

    await waitFor(() =>
      expect(completeSetupCode).toHaveBeenCalledWith({
        company_slug: "acme-staffing-synth",
        email: "client.owner@acme.example.test",
        portal_scope: "client",
        setup_code: "WXYZ-7890",
        new_password: "ClientStrong#2026",
      })
    );
  });

  it("CandidateLoginPage registers account with DPDP consent and prompts immediate Passkey setup", async () => {
    const registerCandidate = vi.fn().mockResolvedValue({ id: "u-cand" });
    const registerPasskeyForCurrentUser = vi.fn().mockResolvedValue({ id: "pk-1" });
    vi.spyOn(AuthModule, "useAuth").mockReturnValue(
      buildAuthStub({ registerCandidate, registerPasskeyForCurrentUser })
    );

    render(
      <MemoryRouter>
        <CandidateLoginPage />
      </MemoryRouter>
    );

    expect(screen.queryByText(/Send 6-Digit OTP/i)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Register Account" }));

    fireEvent.change(screen.getByLabelText("Full Name"), {
      target: { value: "Ananya Candidate" },
    });
    fireEvent.change(screen.getByLabelText("Email"), {
      target: { value: "ananya@example.test" },
    });
    fireEvent.change(screen.getByLabelText(/Password \(min 10 chars\)/i), {
      target: { value: "CandSecure#2026" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Register Candidate Account" }));

    await waitFor(() =>
      expect(registerCandidate).toHaveBeenCalledWith(
        expect.objectContaining({
          email: "ananya@example.test",
          full_name: "Ananya Candidate",
          consent_accepted: true,
        })
      )
    );

    expect(
      await screen.findByRole("button", { name: /Add Passkey Now/i })
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Add Passkey Now/i }));
    await waitFor(() => expect(registerPasskeyForCurrentUser).toHaveBeenCalled());
  });

  it("UsersPage displays direct 24h setup code & QR handoff card when Admin creates user without OTPs", async () => {
    vi.spyOn(AuthModule, "useAuth").mockReturnValue(
      buildAuthStub({
        user: {
          id: "u-admin",
          email: "admin@acme.example.test",
          full_name: "Admin Synth",
          portal_type: "staff",
          department: "HR",
          phone_masked: "",
          is_active: true,
          company: null,
          roles: ["Admin"],
          permissions: {
            "users_roles_settings.create": "all",
            "users_roles_settings.update": "all",
            "users_roles_settings.delete": "all",
          },
        },
      })
    );
    vi.spyOn(api, "fetchUsersApi").mockResolvedValue([]);
    vi.spyOn(api, "fetchRolesApi").mockResolvedValue([
      {
        id: "r-rec",
        name: "Recruiter",
        is_system: true,
        description: "Recruiter",
        permissions: [],
        created_at: "2026-12-01T00:00:00Z",
      },
    ]);
    vi.spyOn(api, "fetchHiringClientsApi").mockResolvedValue([]);
    vi.spyOn(api, "createUserApi").mockResolvedValue({
      id: "u-new",
      email: "newstaff@acme.example.test",
      full_name: "Riya New Staff",
      portal_type: "staff",
      department: "Hiring",
      phone_masked: "",
      is_active: true,
      roles: ["Recruiter"],
      created_at: "2026-12-01T00:00:00Z",
      setup_handoff: {
        setup_code: "ZXCV-4567",
        expires_at: "2026-12-02T12:00:00Z",
        expires_in_hours: 24,
        qr_data_uri: "data:image/svg+xml;base64,PHN2Zy8+",
        portal_scope: "staff",
        company_slug: "acme-staffing-synth",
      },
    });

    render(
      <MemoryRouter>
        <UsersPage />
      </MemoryRouter>
    );

    fireEvent.click(await screen.findByRole("button", { name: "Add User" }));
    fireEvent.change(screen.getByLabelText("Full Name"), {
      target: { value: "Riya New Staff" },
    });
    fireEvent.change(screen.getByLabelText("Email"), {
      target: { value: "newstaff@acme.example.test" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create User" }));

    expect(await screen.findByText("ZXCV-4567")).toBeInTheDocument();
    expect(screen.getByAltText("Direct Setup Code QR")).toBeInTheDocument();
  });

  it("TemplatesPage removes SMS channel and lists Brevo email links-only and WhatsApp", async () => {
    vi.spyOn(AuthModule, "useAuth").mockReturnValue(buildAuthStub());
    vi.spyOn(api, "fetchTemplatesApi").mockResolvedValue([]);

    render(
      <MemoryRouter>
        <TemplatesPage />
      </MemoryRouter>
    );

    expect(await screen.findByText(/Email & WhatsApp Templates/i)).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: /SMS/i })).not.toBeInTheDocument();
  });
});
