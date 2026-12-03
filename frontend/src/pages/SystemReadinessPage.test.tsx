import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import * as api from "@/lib/api";
import { SystemReadinessPage } from "@/pages/SystemReadinessPage";

describe("SystemReadinessPage", () => {
  it("renders live diagnostic metrics and honest mock integration badges", async () => {
    vi.spyOn(api, "fetchSystemStatus").mockResolvedValueOnce({
      status: "degraded",
      phase: "phase-0",
      timestamp: "2026-11-27T10:00:00Z",
      database: {
        engine: "django.db.backends.sqlite3",
        vendor: "sqlite",
        is_postgres: false,
        is_mysql: false,
        fallback_active: true,
        reachable: true,
        error: null,
      },
      redis: {
        reachable: false,
        error: "Connection refused",
      },
      celery: {
        always_eager: true,
        registered_ping_task: true,
      },
      ai_gateway: {
        effective_mode: "mock",
        shared_gateway_enforced: true,
        protected_attributes_filtered: ["age", "caste", "gender"],
      },
      integrations: [
        {
          name: "azure_openai",
          category: "ai",
          configured_mode: "mock",
          effective_mode: "mock",
          credentials_present: false,
          missing_env_vars: ["AZURE_OPENAI_ENDPOINT"],
          notes: "Configured for mock mode (Phase 3+).",
        },
      ],
    });

    render(<SystemReadinessPage />);

    await waitFor(() => {
      expect(screen.getByText("System Readiness & Integration Diagnostics")).toBeInTheDocument();
    });

    expect(screen.getByText("Offline Fallback")).toBeInTheDocument();
    expect(screen.getAllByText("azure_openai").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("System: DEGRADED")).toBeInTheDocument();
  });

  it("renders error alert and retry button when API fails", async () => {
    vi.spyOn(api, "fetchSystemStatus").mockRejectedValueOnce(new Error("Network offline"));

    render(<SystemReadinessPage />);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toBeInTheDocument();
    });

    expect(screen.getByText("Backend diagnostics unreachable")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry Connection" })).toBeInTheDocument();
  });
});
