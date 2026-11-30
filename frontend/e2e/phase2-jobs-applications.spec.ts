import { expect, test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const MOCK_MAILBOX = path.resolve("../backend/tmp_mock_mailbox.json");

function makeMinimalPdfBuffer(label: string): Buffer {
  return Buffer.from(
    `%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\n% ${label} synthetic resume\n%%EOF\n`,
    "utf-8"
  );
}

function readLatestOtpFor(email: string): string {
  const raw = fs.readFileSync(MOCK_MAILBOX, "utf-8");
  const entries = JSON.parse(raw) as Array<{ to: string; otp?: string }>;
  const match = [...entries].reverse().find((item) => item.to === email && item.otp);
  if (!match || !match.otp) {
    throw new Error(`No mock OTP found in ${MOCK_MAILBOX} for ${email}`);
  }
  return match.otp;
}

test.describe("Phase 2 M2 Jobs, Approval, Public Career Application & Duplicate Linking", () => {
  test("End-to-end Recruiter -> HR Approval -> Career Apply -> Duplicate Detection -> Private CV", async ({
    page,
  }) => {
    test.setTimeout(90000);
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    page.on("pageerror", (err) => pageErrors.push(String(err)));

    const suffix = Date.now().toString().slice(-6);
    const jobTitle = `E2E Cloud Data Engineer ${suffix}`;
    const mobileTenDigits = `9876${suffix}`;
    const candidateEmail1 = `e2e.cand1.${suffix}@synth-crm.invalid`;
    const candidateEmail2 = `e2e.cand2.${suffix}@synth-crm.invalid`;

    // 1. Desktop: Recruiter signs in, creates a Draft job, submits for approval (cannot self-approve)
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("recruiter@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await expect(page.getByRole("link", { name: /^Jobs$/i })).toBeVisible();
    await page.getByRole("link", { name: /^Jobs$/i }).click();

    await page.getByRole("button", { name: /Create Job/i }).click();
    await page.getByLabel("Job Title").fill(jobTitle);
    await page.getByLabel("Job Description").fill("Build Django, MySQL 8, and Celery services.");
    await page.getByRole("button", { name: "Create Draft Job" }).click();

    await expect(page.getByText(new RegExp(`Draft job "${jobTitle}" created`, "i"))).toBeVisible();
    const jobLink = page.getByRole("link", { name: jobTitle });
    await expect(jobLink).toBeVisible();

    const createdCard = page.locator("div").filter({ has: jobLink }).first();
    await createdCard.getByRole("button", { name: "Submit for Approval" }).first().click();
    await expect(page.getByText(new RegExp(`"${jobTitle}" submitted for approval`, "i"))).toBeVisible();
    await expect(page.getByRole("button", { name: "Approve & Publish" })).toHaveCount(0);

    await page.getByRole("button", { name: "Sign Out" }).click();

    // 2. HR Manager signs in and approves + publishes the job
    await page.getByLabel("Work Email").fill("hrmanager@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await page.getByRole("link", { name: /^Jobs$/i }).click();
    await expect(page.getByRole("link", { name: jobTitle })).toBeVisible();
    await page.screenshot({ path: "test-results/phase2-desktop-jobs.png", fullPage: true });

    await page.getByRole("button", { name: "Pending Approval" }).click();
    const pendingCard = page
      .locator("div")
      .filter({ has: page.getByRole("link", { name: jobTitle }) })
      .first();
    await expect(pendingCard).toBeVisible({ timeout: 15000 });
    await pendingCard.getByRole("button", { name: "Approve & Publish" }).first().click();
    await expect(
      page.getByText(new RegExp(`"${jobTitle}" approved and published`, "i"))
    ).toBeVisible({ timeout: 15000 });

    // 3. Public Career Page on Tablet viewport: browse published job and apply with PDF + DPDP consent
    await page.setViewportSize({ width: 768, height: 1024 });
    await page.goto("/careers/acme-staffing-synth", { waitUntil: "networkidle" });
    await expect(page.getByText(jobTitle)).toBeVisible();
    await page.screenshot({ path: "test-results/phase2-career-tablet.png", fullPage: true });

    const tabletOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth
    );
    expect(tabletOverflow).toBe(false);

    await page
      .locator("div")
      .filter({ hasText: jobTitle })
      .getByRole("link", { name: /View Details & Apply/i })
      .first()
      .click();

    await page.getByLabel("Full Name").fill("Ananya E2E Candidate");
    await page.getByLabel("Email Address").fill(candidateEmail1);
    await page.getByLabel(/Indian Mobile/i).fill(mobileTenDigits);
    await page.getByLabel(/Resume \/ CV/i).setInputFiles({
      name: "ananya_e2e_cv.pdf",
      mimeType: "application/pdf",
      buffer: makeMinimalPdfBuffer("Ananya E2E"),
    });
    await page.getByRole("button", { name: "Submit Application" }).click();
    await expect(page.getByRole("alert")).toContainText(/DPDP data processing consent/i);

    await page.getByRole("checkbox").check();
    await page.getByRole("button", { name: "Submit Application" }).click();
    await expect(page.getByText("Application Received")).toBeVisible({ timeout: 15000 });
    await expect(page.getByText(`+91******${mobileTenDigits.slice(-4)}`)).toBeVisible();

    // 4. Apply to second open job with DIFFERENT email but SAME +91 phone -> Duplicate Linked!
    await page.goto("/careers/acme-staffing-synth/jobs/senior-python-engineer-acme", {
      waitUntil: "networkidle",
    });
    await page.getByLabel("Full Name").fill("Ananya E2E Candidate");
    await page.getByLabel("Email Address").fill(candidateEmail2);
    await page.getByLabel(/Indian Mobile/i).fill(`+91 ${mobileTenDigits}`);
    await page.getByLabel(/Resume \/ CV/i).setInputFiles({
      name: "ananya_second_cv.pdf",
      mimeType: "application/pdf",
      buffer: makeMinimalPdfBuffer("Ananya Second"),
    });
    await page.getByRole("checkbox").check();
    await page.getByRole("button", { name: "Submit Application" }).click();
    await expect(page.getByText("Application Received")).toBeVisible({ timeout: 15000 });
    await expect(page.getByText(/Existing profile linked:/i)).toBeVisible({ timeout: 15000 });

    // 5. Re-apply with exact same email on same job -> 409 duplicate notice
    await page.reload({ waitUntil: "networkidle" });
    await page.getByLabel("Full Name").fill("Ananya E2E Candidate");
    await page.getByLabel("Email Address").fill(candidateEmail1);
    await page.getByLabel(/Indian Mobile/i).fill(mobileTenDigits);
    await page.getByRole("checkbox").check();
    await page.getByRole("button", { name: "Submit Application" }).click();
    await expect(page.getByRole("alert")).toContainText(/already applied/i);

    // 6. Staff Applications screen on Phone (390x844): verify Duplicate Linked + CV Download + zero overflow
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/app/applications", { waitUntil: "networkidle" });
    await expect(page.getByText("Duplicate Linked").first()).toBeVisible();
    await page.screenshot({ path: "test-results/phase2-phone-applications.png", fullPage: true });

    const phoneOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth
    );
    expect(phoneOverflow).toBe(false);

    const [download] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: "Download CV" }).first().click(),
    ]);
    expect(download.suggestedFilename()).toContain(".pdf");

    expect(pageErrors, `Page errors: ${pageErrors.join(" | ")}`).toHaveLength(0);
    const unexpectedConsoleErrors = consoleErrors.filter((m) => !m.includes("409"));
    expect(
      unexpectedConsoleErrors,
      `Unexpected console errors: ${unexpectedConsoleErrors.join(" | ")}`
    ).toHaveLength(0);
  });

  test("Client Portal approves pending agency job and Candidate Portal shows own application", async ({
    page,
  }) => {
    test.setTimeout(90000);
    const suffix = Date.now().toString().slice(-6);
    const agencyJobTitle = `E2E Agency Lead ${suffix}`;

    // Create and submit an Agency Job as Acme HR Manager
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("hrmanager@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await page.getByRole("link", { name: /^Jobs$/i }).click();
    await page.getByRole("button", { name: /Create Job/i }).click();
    await page.getByLabel("Job Title").fill(agencyJobTitle);
    await page.getByLabel("Job Description").fill("Agency client approved role.");
    await page.getByLabel(/Agency Job/i).check();
    await page.getByRole("button", { name: "Create Draft Job" }).click();
    await expect(page.getByRole("link", { name: agencyJobTitle })).toBeVisible();

    const card = page.locator("div").filter({ has: page.getByRole("link", { name: agencyJobTitle }) }).first();
    await card.getByRole("button", { name: "Submit for Approval" }).first().click();
    await expect(page.getByText(new RegExp(`"${agencyJobTitle}" submitted for approval`, "i"))).toBeVisible();
    await page.getByRole("button", { name: "Sign Out" }).click();

    // Sign into Client Portal and approve agency job
    await page.goto("/client/login", { waitUntil: "networkidle" });
    await page.getByLabel("Client Email").fill("client@acme.example.test");
    await page.getByRole("button", { name: "Send 6-Digit OTP" }).click();
    await expect(page.getByLabel(/6-Digit Email Verification Code/i)).toBeVisible({
      timeout: 15000,
    });
    const clientOtp = readLatestOtpFor("client@acme.example.test");
    await page.getByLabel(/6-Digit Email Verification Code/i).fill(clientOtp);
    await page.getByRole("button", { name: "Verify & Enter" }).click();

    await expect(page.getByText(agencyJobTitle)).toBeVisible({ timeout: 15000 });
    const clientJobRow = page.locator("div").filter({ hasText: agencyJobTitle }).first();
    await clientJobRow.getByRole("button", { name: "Approve Job Post" }).first().click();
    await expect(page.getByText(/approved and published/i)).toBeVisible({ timeout: 15000 });
    await page.getByRole("button", { name: "Sign Out" }).click();
    await expect(page.getByRole("heading", { name: /Client Portal Login/i })).toBeVisible({
      timeout: 10000,
    });

    // Candidate applies to newly Client-approved job as candidate@acme.example.test
    await page.goto("/careers/acme-staffing-synth", { waitUntil: "networkidle" });
    await page
      .locator("div")
      .filter({ hasText: agencyJobTitle })
      .getByRole("link", { name: /View Details & Apply/i })
      .first()
      .click();
    await page.getByLabel("Full Name").fill("Vikram Synth");
    await page.getByLabel("Email Address").fill("candidate@acme.example.test");
    await page.getByLabel(/Indian Mobile/i).fill("9000033333");
    await page.getByRole("checkbox").check();
    await page.getByRole("button", { name: "Submit Application" }).click();
    await expect(page.getByText("Application Received")).toBeVisible({ timeout: 15000 });

    // Verify application appears inside Candidate Portal after OTP login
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

    await expect(page.getByText("My Applications")).toBeVisible({ timeout: 15000 });
    await expect(page.getByText(agencyJobTitle)).toBeVisible();
  });
});
