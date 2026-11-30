import { expect, test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const MOCK_MAILBOX = path.resolve("../backend/tmp_mock_mailbox.json");

function readLatestOtpFor(email: string): string {
  const raw = fs.readFileSync(MOCK_MAILBOX, "utf-8");
  const entries = JSON.parse(raw) as Array<{ to: string; otp?: string }>;
  const match = [...entries].reverse().find((item) => item.to === email && item.otp);
  if (!match || !match.otp) {
    throw new Error(`No mock OTP found in ${MOCK_MAILBOX} for ${email}`);
  }
  return match.otp;
}

test.describe("Phase 1 M1 Multi-Tenant Auth, Dynamic RBAC & Portal Isolation", () => {
  test("Staff Admin workflow across Desktop, Tablet, and Phone + Company B isolation", async ({
    page,
    request,
  }) => {
    test.setTimeout(60000);
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    page.on("pageerror", (err) => pageErrors.push(String(err)));

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/", { waitUntil: "networkidle" });
    await expect(page.getByRole("heading", { name: /Select Your Recruitment Portal/i })).toBeVisible();

    // Staff login as Company A (Acme) Admin
    await page.getByRole("link", { name: "Staff Sign In" }).click();
    await page.getByLabel("Work Email").fill("admin@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await expect(page.getByRole("heading", { name: /Welcome, Asha Synth/i })).toBeVisible({
      timeout: 15000,
    });
    await expect(page.getByText("acme-staffing-synth").first()).toBeVisible({ timeout: 15000 });

    // Notifications bell check
    await page.getByRole("button", { name: "Notifications" }).click();
    await expect(page.getByRole("region", { name: "Notifications panel" })).toBeVisible();
    await page.screenshot({ path: "test-results/phase1-desktop.png", fullPage: true });
    await page.getByRole("button", { name: "Close" }).click();

    // Users screen: verify zero Horizon users visible
    await page.getByRole("link", { name: /Users & Roles/i }).click();
    await expect(page.getByRole("table").getByText("admin@acme.example.test")).toBeVisible();
    await expect(page.getByText("admin@horizon.example.test")).toHaveCount(0);

    // Roles Matrix screen: verify Recruiter role and save dynamic audit reason
    await page.getByRole("link", { name: /Permissions Matrix/i }).click();
    await page.getByRole("button", { name: /Recruiter/i }).click();
    await page.getByLabel("Audit Reason for Change").fill("Playwright Phase 1 matrix check");
    await page.getByRole("button", { name: "Save Role Matrix" }).click();
    await expect(page.getByText(/Updated permissions for Recruiter/i)).toBeVisible({
      timeout: 15000,
    });

    // Company Settings screen: check 90-day retention and weights
    await page.getByRole("link", { name: /Company Settings/i }).click();
    await expect(page.getByLabel(/Recording Retention/i)).toHaveValue("90");
    await page.getByRole("button", { name: "Save Company Settings" }).click();
    await expect(page.getByText(/Company settings and rule defaults saved/i)).toBeVisible({
      timeout: 15000,
    });

    // Templates screen: filter and create template
    await page.getByRole("link", { name: /Message Templates/i }).click();
    const uniqueCode = `e2e_tpl_${Date.now()}`;
    const tplTitle = `Playwright E2E Notice ${uniqueCode}`;
    await page.getByLabel("Template Code").fill(uniqueCode);
    await page.getByLabel("Display Name").fill(tplTitle);
    await page.getByLabel("Body").fill("Hello synthetic candidate.");
    await page.getByRole("button", { name: "Create Template" }).click();
    await expect(page.getByRole("heading", { name: tplTitle })).toBeVisible({ timeout: 15000 });

    // Audit logs screen & CSV export
    await page.getByRole("link", { name: /Audit Logs/i }).click();
    await expect(
      page.getByRole("table").getByText("rbac.role_permissions_updated").first()
    ).toBeVisible();
    const [download] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: "Export CSV" }).click(),
    ]);
    expect(download.suggestedFilename()).toContain("audit_logs");

    // Verify Tablet and Phone responsive rendering with zero horizontal overflow
    await page.setViewportSize({ width: 768, height: 1024 });
    await page.waitForTimeout(200);
    const tabletOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth
    );
    expect(tabletOverflow).toBe(false);
    await page.screenshot({ path: "test-results/phase1-tablet.png", fullPage: true });

    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(200);
    const phoneOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth
    );
    expect(phoneOverflow).toBe(false);
    await page.screenshot({ path: "test-results/phase1-phone.png", fullPage: true });

    // Sign out and verify Company B (Horizon) cannot see Company A template
    await page.getByRole("button", { name: "Sign Out" }).click();
    await expect(
      page.getByRole("heading", { name: /Sign in to Staff Workspace/i })
    ).toBeVisible({ timeout: 15000 });

    await page.getByLabel("Work Email").fill("admin@horizon.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("horizon-tech-synth");
    await page.getByRole("button", { name: "Sign In" }).click();
    await expect(page.getByRole("heading", { name: /Welcome, Neha Synth/i })).toBeVisible({
      timeout: 15000,
    });

    await page.getByRole("button", { name: "Toggle navigation menu" }).click();
    await page.getByRole("link", { name: /Message Templates/i }).click();
    await expect(page.getByRole("heading", { name: tplTitle })).toHaveCount(0);

    // Direct API tenant check
    const apiBase = process.env.PLAYWRIGHT_API_URL || "http://127.0.0.1:8000";
    const horizonToken = await page.evaluate(() => sessionStorage.getItem("crm_access_token"));
    const templatesRes = await request.get(`${apiBase}/api/v1/templates/`, {
      headers: { Authorization: `Bearer ${horizonToken}` },
    });
    expect(templatesRes.status()).toBe(200);
    const horizonTemplates = await templatesRes.json();
    expect(horizonTemplates.some((t: { code: string }) => t.code === uniqueCode)).toBe(false);

    expect(consoleErrors).toEqual([]);
    expect(pageErrors).toEqual([]);
  });

  test("Client and Candidate OTP portal logins enforce strict portal boundary", async ({
    page,
    request,
  }) => {
    const apiBase = process.env.PLAYWRIGHT_API_URL || "http://127.0.0.1:8000";

    // Client OTP login
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/client/login", { waitUntil: "networkidle" });
    await page.getByLabel("Client Email").fill("client@acme.example.test");
    await page.getByRole("button", { name: "Send 6-Digit OTP" }).click();
    await expect(page.getByLabel(/6-Digit Email Verification Code/i)).toBeVisible({
      timeout: 15000,
    });

    const clientOtp = readLatestOtpFor("client@acme.example.test");
    await page.getByLabel(/6-Digit Email Verification Code/i).fill(clientOtp);
    await page.getByRole("button", { name: "Verify & Enter" }).click();
    await expect(page.getByText("Portal: CLIENT")).toBeVisible({ timeout: 15000 });

    // Client blocked from Staff /app and Staff APIs
    const clientToken = await page.evaluate(() => sessionStorage.getItem("crm_access_token"));
    const blockedStaffApi = await request.get(`${apiBase}/api/v1/users/`, {
      headers: { Authorization: `Bearer ${clientToken}` },
    });
    expect(blockedStaffApi.status()).toBe(403);

    await page.goto("/app", { waitUntil: "networkidle" });
    await expect(page.getByText("Portal Access Restricted")).toBeVisible();
    await page.getByRole("button", { name: "Sign Out" }).click();

    // Candidate OTP login with DPDP consent
    await page.goto("/candidate/login", { waitUntil: "networkidle" });
    await page.getByLabel("Candidate Email").fill("candidate@acme.example.test");
    await page.getByRole("button", { name: "Send 6-Digit OTP" }).click();
    await expect(page.getByLabel(/6-Digit Email Verification Code/i)).toBeVisible({
      timeout: 15000,
    });

    const candOtp = readLatestOtpFor("candidate@acme.example.test");
    await page.getByLabel(/6-Digit Email Verification Code/i).fill(candOtp);
    await page.getByRole("checkbox").check();
    await page.getByRole("button", { name: "Verify & Continue" }).click();
    await expect(page.getByText("Portal: CANDIDATE")).toBeVisible({ timeout: 15000 });

    const candToken = await page.evaluate(() => sessionStorage.getItem("crm_access_token"));
    const blockedCompanyApi = await request.get(`${apiBase}/api/v1/company/`, {
      headers: { Authorization: `Bearer ${candToken}` },
    });
    expect(blockedCompanyApi.status()).toBe(403);

    await page.goto("/app/settings", { waitUntil: "networkidle" });
    await expect(page.getByText("Portal Access Restricted")).toBeVisible();
  });
});
