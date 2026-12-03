import { expect, test } from "@playwright/test";

const PUBLIC_ROUTES = [
  "/",
  "/careers/acme-staffing-synth",
  "/login",
  "/client/login",
  "/candidate/login",
  "/system-readiness",
];

const STAFF_ROUTES = [
  "/app",
  "/app/jobs",
  "/app/applications",
  "/app/candidates",
  "/app/screening",
  "/app/aptitude",
  "/app/proctoring",
  "/app/interviews",
  "/app/round2",
  "/app/hr-interviews",
  "/app/offers",
  "/app/onboarding",
  "/app/analytics",
  "/app/privacy",
  "/app/release-readiness",
  "/app/chatbot",
  "/app/users",
  "/app/roles",
  "/app/templates",
  "/app/audit-logs",
  "/app/settings",
];

test.describe("Phase 8 Final Acceptance — Phone Sweep (390x844), Accessibility & Security", () => {
  test("every public, staff, client & candidate route works at phone width without overflow or errors", async ({
    page,
  }) => {
    test.setTimeout(180000);
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    page.on("pageerror", (err) => pageErrors.push(String(err)));

    await page.setViewportSize({ width: 390, height: 844 });
    await page.emulateMedia({ reducedMotion: "reduce" });

    // 1. Verify all Public & Auth entry routes at Phone size + baseline a11y attributes
    for (const route of PUBLIC_ROUTES) {
      await page.goto(route, { waitUntil: "networkidle" });
      await expect(page.locator("h1, h2, h3").first()).toBeVisible({ timeout: 15000 });
      const metrics = await page.evaluate(() => ({
        lang: document.documentElement.lang,
        overflowX: document.documentElement.scrollWidth > document.documentElement.clientWidth,
        primary: getComputedStyle(document.documentElement)
          .getPropertyValue("--color-primary")
          .trim()
          .toLowerCase(),
      }));
      expect(metrics.lang).toBe("en");
      expect(metrics.primary).toBe("#2563eb");
      expect(metrics.overflowX, `Horizontal overflow on ${route} at 390x844`).toBe(false);
    }

    // 2. Staff Admin logs in and sweeps every Staff module route at 390x844 Phone size
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("admin@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();
    await expect(page.getByRole("heading", { name: /Welcome, Asha Synth/i })).toBeVisible({
      timeout: 15000,
    });

    for (const route of STAFF_ROUTES) {
      await page.goto(route, { waitUntil: "networkidle" });
      await expect(page.getByRole("main")).toBeVisible({ timeout: 15000 });
      const overflowX = await page.evaluate(
        () => document.documentElement.scrollWidth > document.documentElement.clientWidth
      );
      expect(overflowX, `Horizontal overflow on staff route ${route} at 390x844`).toBe(false);
    }

    await page.getByRole("button", { name: "Sign Out" }).click();

    // 3. Client Portal at 390x844 Phone size
    await page.goto("/client/login", { waitUntil: "networkidle" });
    await page.getByLabel("Client Email").fill("client@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByRole("button", { name: "Sign In to Client Portal" }).click();
    await expect(page.getByText("Portal: CLIENT")).toBeVisible({ timeout: 15000 });
    const clientOverflowX = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth
    );
    expect(clientOverflowX, "Horizontal overflow on /client at 390x844").toBe(false);
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 4. Candidate Portal & Offers routes at 390x844 Phone size
    await page.goto("/candidate/login", { waitUntil: "networkidle" });
    await page.getByLabel("Candidate Email").fill("candidate@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByRole("checkbox").check();
    await page.getByRole("button", { name: "Sign In to Candidate Portal" }).click();
    await expect(page.getByText("Portal: CANDIDATE")).toBeVisible({ timeout: 15000 });

    for (const route of ["/candidate", "/candidate/offers"]) {
      await page.goto(route, { waitUntil: "networkidle" });
      await expect(page.locator("h1, h2, h3").first()).toBeVisible({ timeout: 15000 });
      const candOverflowX = await page.evaluate(
        () => document.documentElement.scrollWidth > document.documentElement.clientWidth
      );
      expect(candOverflowX, `Horizontal overflow on ${route} at 390x844`).toBe(false);
    }

    expect(pageErrors, `Page errors: ${pageErrors.join(" | ")}`).toHaveLength(0);
    expect(consoleErrors, `Console errors: ${consoleErrors.join(" | ")}`).toHaveLength(0);
  });
});
