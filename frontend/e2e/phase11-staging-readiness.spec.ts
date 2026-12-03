import { expect, test } from "@playwright/test";

test.describe("Phase 11 Staging, Backup & Release Readiness UI", () => {
  test("Admin Release Readiness across Desktop/Tablet + Recruiter RBAC guard on Phone", async ({
    page,
  }) => {
    test.setTimeout(180000);
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    page.on("pageerror", (err) => pageErrors.push(String(err)));

    // 1. Desktop (1440x900): Admin checks staging pre-flight, artifacts, Celery Beat & Marketplace status
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("admin@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await page.getByRole("link", { name: "Release Readiness" }).click();
    await expect(
      page.getByRole("heading", { name: /Azure Staging, Backup & Release Readiness/i })
    ).toBeVisible({ timeout: 15000 });
    await expect(page.getByText(/POSTGRESQL · 0 pending/i)).toBeVisible({ timeout: 15000 });
    await expect(page.getByText(/5 Protected Jobs/i)).toBeVisible();
    await expect(page.getByText("Azure PostgreSQL B1MS & Linux VM Bicep Stack")).toBeVisible();
    await expect(page.getByText("Staging Deployment & Rollback Runbook")).toBeVisible();
    await expect(
      page.getByText("/jobs/recording-cleanup", { exact: true })
    ).toBeVisible();
    await expect(page.getByText("MOCK").first()).toBeVisible();

    await page.getByRole("button", { name: "Refresh Readiness" }).click();
    await expect(
      page.getByRole("heading", { name: /Azure Staging, Backup & Release Readiness/i })
    ).toBeVisible();
    await page.screenshot({
      path: "test-results/phase11-release-readiness-desktop.png",
      fullPage: true,
    });
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 2. Tablet (768x1024): Admin verifies zero overflow on responsive layout
    await page.setViewportSize({ width: 768, height: 1024 });
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("admin@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await page.getByRole("button", { name: "Toggle navigation menu" }).click();
    await page.getByRole("link", { name: "Release Readiness" }).click();
    await expect(
      page.getByRole("heading", { name: /Azure Staging, Backup & Release Readiness/i })
    ).toBeVisible({ timeout: 15000 });
    await expect(page.getByText(/POSTGRESQL · 0 pending/i)).toBeVisible({ timeout: 15000 });

    const tabletOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth
    );
    expect(tabletOverflow).toBe(false);
    await page.screenshot({
      path: "test-results/phase11-release-readiness-tablet.png",
      fullPage: true,
    });
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 3. Phone (390x844): Recruiter blocked from Release Readiness; public /system-readiness clean
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("recruiter@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await page.getByRole("button", { name: "Toggle navigation menu" }).click();
    await expect(page.getByRole("link", { name: "Release Readiness" })).toHaveCount(0);

    await page.goto("/app/release-readiness", { waitUntil: "networkidle" });
    await expect(
      page.getByRole("heading", { name: /Azure Staging, Backup & Release Readiness/i })
    ).toHaveCount(0);

    await page.goto("/system-readiness", { waitUntil: "networkidle" });
    await expect(
      page.getByRole("heading", { name: /System Readiness & Integration Diagnostics/i })
    ).toBeVisible({ timeout: 15000 });
    const phoneOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth
    );
    expect(phoneOverflow).toBe(false);
    await page.screenshot({
      path: "test-results/phase11-release-readiness-phone.png",
      fullPage: true,
    });

    expect(pageErrors, `Page errors: ${pageErrors.join(" | ")}`).toHaveLength(0);
    const unexpectedConsoleErrors = consoleErrors.filter(
      (msg) => !msg.includes("403") && !msg.includes("400")
    );
    expect(
      unexpectedConsoleErrors,
      `Console errors: ${unexpectedConsoleErrors.join(" | ")}`
    ).toHaveLength(0);
  });
});
