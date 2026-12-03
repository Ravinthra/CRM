import { expect, test } from "@playwright/test";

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

  test("Client 24h Setup Code, Candidate Registration, Passkeys & Portal Isolation", async ({
    page,
    request,
  }) => {
    test.setTimeout(120000);
    const apiBase = process.env.PLAYWRIGHT_API_URL || "http://127.0.0.1:8000";
    const cdp = await page.context().newCDPSession(page);
    await cdp.send("WebAuthn.enable");
    await cdp.send("WebAuthn.addVirtualAuthenticator", {
      options: {
        protocol: "ctap2",
        transport: "internal",
        hasResidentKey: true,
        hasUserVerification: true,
        isUserVerified: true,
      },
    });

    const suffix = Date.now().toString().slice(-6);
    const setupClientEmail = `p2.client.${suffix}@acme.example.test`;
    const candRegEmail = `p2.cand.${suffix}@acme.example.test`;

    // 1. Admin issues a 24h direct Setup Code for a new Client user (never emailed)
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("admin@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();
    await expect(page.getByRole("heading", { name: /Welcome, Asha Synth/i })).toBeVisible({
      timeout: 15000,
    });

    await page.getByRole("link", { name: /Users & Roles/i }).click();
    await page.getByRole("button", { name: "Add User" }).click();
    await page.getByLabel("Full Name").fill(`Setup Client ${suffix}`);
    await page.getByLabel("Email", { exact: true }).fill(setupClientEmail);
    await page.getByLabel("Portal Scope").selectOption("client");
    await page.getByRole("button", { name: "Create User" }).click();
    const setupCodeEl = page.locator("p.font-mono").first();
    await expect(setupCodeEl).toBeVisible({ timeout: 15000 });
    const setupCode = (await setupCodeEl.innerText()).trim();
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 2. Client redeems 24h Setup Code, enrolls Passkey, re-authenticates via Passkey & verifies isolation
    await page.goto("/client/login", { waitUntil: "networkidle" });
    await page.getByRole("button", { name: "Setup Code (24h)" }).click();
    await page.getByLabel("Agency Company Slug").fill("acme-staffing-synth");
    await page.getByLabel("Client Email").fill(setupClientEmail);
    await page.getByLabel("24h Setup Code").fill(setupCode);
    await page.getByLabel(/Create Password/i).fill("ClientSetup#2026!");
    await page.getByRole("button", { name: /Set Password & Enter Client Portal/i }).click();
    await expect(page.getByText("Portal: CLIENT")).toBeVisible({ timeout: 15000 });

    await page.getByRole("button", { name: /Register New Passkey/i }).click();
    await expect(page.getByText(/registered cleanly/i)).toBeVisible({ timeout: 15000 });
    await page.getByRole("button", { name: "Sign Out" }).click();

    await page.getByLabel("Client Email").fill(setupClientEmail);
    await page.getByRole("button", { name: /Continue with Passkey/i }).click();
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

    // 3. Candidate registers with Email + Password + DPDP consent, adds Passkey, signs in via Passkey
    await page.goto("/candidate/login", { waitUntil: "networkidle" });
    await page.getByRole("button", { name: "Register Account" }).click();
    await page.getByLabel("Company Career Slug").fill("acme-staffing-synth");
    await page.getByLabel("Full Name").fill(`Passkey Cand ${suffix}`);
    await page.getByLabel("Email", { exact: true }).fill(candRegEmail);
    await page.getByLabel(/Password \(min 10 chars\)/i).fill("CandPass#2026!");
    await page.getByRole("checkbox").check();
    await page.getByRole("button", { name: "Register Candidate Account" }).click();
    await expect(page.getByRole("button", { name: /Add Passkey Now/i })).toBeVisible({
      timeout: 15000,
    });
    await page.getByRole("button", { name: /Add Passkey Now/i }).click();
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
