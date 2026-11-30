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

function makeRealPdfBuffer(lines: string[]): Buffer {
  const ops = ["BT", "/F1 12 Tf", "50 750 Td", "14 TL"];
  lines.forEach((ln, idx) => {
    const esc = ln.replace(/\\/g, "\\\\").replace(/\(/g, "\\(").replace(/\)/g, "\\)");
    if (idx === 0) ops.push(`(${esc}) Tj`);
    else ops.push(`T* (${esc}) Tj`);
  });
  ops.push("ET");
  const stream = Buffer.from(ops.join("\n"), "latin1");
  const objs = [
    Buffer.from("1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"),
    Buffer.from("2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"),
    Buffer.from(
      "3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n"
    ),
    Buffer.concat([
      Buffer.from(`4 0 obj << /Length ${stream.length} >> stream\n`),
      stream,
      Buffer.from("\nendstream\nendobj\n"),
    ]),
    Buffer.from("5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n"),
  ];
  const chunks: Buffer[] = [Buffer.from("%PDF-1.4\n")];
  let cursor = chunks[0].length;
  const offsets: number[] = [];
  for (const obj of objs) {
    offsets.push(cursor);
    chunks.push(obj);
    cursor += obj.length;
  }
  const xrefStart = cursor;
  chunks.push(Buffer.from(`xref\n0 ${objs.length + 1}\n0000000000 65535 f \n`));
  for (const off of offsets) {
    chunks.push(Buffer.from(`${String(off).padStart(10, "0")} 00000 n \n`));
  }
  chunks.push(
    Buffer.from(
      `trailer << /Size ${objs.length + 1} /Root 1 0 R >>\nstartxref\n${xrefStart}\n%%EOF\n`
    )
  );
  return Buffer.concat(chunks);
}

test.describe("Phase 5 M4 Aptitude Tests & Browser Proctoring", () => {
  test("Question Bank -> Invite -> Device/Consent Gate -> 3-Strike Freeze -> Recruiter Evidence Review", async ({
    page,
  }) => {
    test.setTimeout(150000);
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    page.on("pageerror", (err) => pageErrors.push(String(err)));

    // Provide synthetic canvas video/audio MediaStream tracks for headless proctoring checks
    await page.addInitScript(() => {
      const makeSyntheticStream = () => {
        const canvas = document.createElement("canvas");
        canvas.width = 320;
        canvas.height = 180;
        const ctx = canvas.getContext("2d");
        if (ctx) {
          ctx.fillStyle = "#2563EB";
          ctx.fillRect(0, 0, 320, 180);
          ctx.fillStyle = "#FFFFFF";
          ctx.fillText("Synthetic Candidate Camera", 40, 90);
        }
        const stream = canvas.captureStream(5);
        try {
          const ac = new AudioContext();
          const osc = ac.createOscillator();
          const dest = ac.createMediaStreamDestination();
          osc.connect(dest);
          osc.start();
          dest.stream.getAudioTracks().forEach((t) => stream.addTrack(t));
        } catch {
          // Ignore headless audio fallback
        }
        return stream;
      };
      if (navigator.mediaDevices) {
        navigator.mediaDevices.getUserMedia = async () => makeSyntheticStream();
        navigator.mediaDevices.getDisplayMedia = async () => makeSyntheticStream();
      }
    });

    const suffix = Date.now().toString().slice(-6);
    const jobTitle = `P5 E2E Aptitude Role ${suffix}`;

    // 1. Recruiter creates & submits a fresh role; HR approves & publishes it
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("recruiter@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await page.getByRole("link", { name: /^Jobs$/i }).click();
    await page.getByRole("button", { name: /Create Job/i }).click();
    await page.getByLabel("Job Title").fill(jobTitle);
    await page.getByLabel("Job Description").fill("Aptitude and proctoring E2E test role.");
    await page.getByRole("button", { name: "Create Draft Job" }).click();

    const jobLink = page.getByRole("link", { name: jobTitle });
    await expect(jobLink).toBeVisible({ timeout: 15000 });
    const createdCard = page.locator("div").filter({ has: jobLink }).first();
    await createdCard.getByRole("button", { name: "Submit for Approval" }).first().click();
    await expect(
      page.getByText(new RegExp(`"${jobTitle}" submitted for approval`, "i"))
    ).toBeVisible({ timeout: 15000 });
    await page.getByRole("button", { name: "Sign Out" }).click();

    await page.getByLabel("Work Email").fill("hrmanager@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await page.getByRole("link", { name: /^Jobs$/i }).click();
    await page.getByRole("button", { name: "Pending Approval" }).click();
    await page.getByRole("button", { name: "Approve & Publish" }).first().click();
    await expect(
      page.getByText(new RegExp(`"${jobTitle}" approved and published`, "i"))
    ).toBeVisible({ timeout: 15000 });
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 2. Candidate applies cleanly to the fresh role
    await page.goto("/careers/acme-staffing-synth", { waitUntil: "networkidle" });
    await expect(page.getByRole("heading", { name: jobTitle })).toBeVisible({ timeout: 15000 });
    await page.goto(`/careers/acme-staffing-synth/jobs/p5-e2e-aptitude-role-${suffix}`, {
      waitUntil: "networkidle",
    });
    await expect(page.getByRole("heading", { name: jobTitle })).toBeVisible({ timeout: 15000 });
    await page.getByLabel("Full Name").fill("Kavya Synth");
    await page.getByLabel("Email Address").fill("candidate@acme.example.test");
    await page.getByLabel(/Indian Mobile/i).fill("9000000107");
    await page.getByLabel(/Resume \/ CV/i).setInputFiles({
      name: "kavya_p5.pdf",
      mimeType: "application/pdf",
      buffer: makeRealPdfBuffer([
        "Kavya Synth",
        "Skills: Python, Django, DRF, MySQL 8, Celery",
        "Experience: 5 years Backend Engineer",
      ]),
    });
    await page.getByRole("checkbox").check();
    await page.getByRole("button", { name: "Submit Application" }).click();
    await expect(page.getByText(/Application Received/i)).toBeVisible({
      timeout: 15000,
    });

    // 3. Recruiter logs into Staff workspace, builds aptitude test on fresh role, invites candidate@acme.example.test
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("recruiter@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await page.getByRole("link", { name: /Aptitude & Bank/i }).click();
    await expect(page.getByRole("heading", { name: /Aptitude Assessments/i })).toBeVisible({
      timeout: 15000,
    });

    const jobOptVal = await page
      .locator("#test-job option", { hasText: jobTitle })
      .first()
      .getAttribute("value");
    expect(jobOptVal).toBeTruthy();
    await page.getByLabel("Job Requisition").selectOption(jobOptVal!);

    const quizTitle = `P5 E2E Proctored Quiz ${suffix}`;
    await page.getByLabel("Assessment Title").fill(quizTitle);
    await page.getByRole("button", { name: "Create Aptitude Test" }).click();
    await expect(page.getByText(new RegExp(`"${quizTitle}" created`, "i"))).toBeVisible({
      timeout: 15000,
    });

    const appSelect = page.getByLabel("Select candidate application to invite");
    const appOpt = appSelect.locator("option", { hasText: "candidate@acme.example.test" }).first();
    await expect(appOpt).toBeAttached({ timeout: 15000 });
    const appOptVal = await appOpt.getAttribute("value");
    expect(appOptVal).toBeTruthy();
    await appSelect.selectOption(appOptVal!);
    await page.getByRole("button", { name: "Send Test Invite" }).click();
    await expect(page.getByText(/Invited .* with .* randomized questions/i)).toBeVisible({
      timeout: 15000,
    });

    await page.getByRole("button", { name: "Sign Out" }).click();

    // 3. Candidate signs in via OTP -> opens newly assigned proctored test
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

    await expect(page.getByText(quizTitle, { exact: true })).toBeVisible({ timeout: 15000 });
    await page
      .locator("div")
      .filter({ has: page.getByText(quizTitle, { exact: true }) })
      .getByRole("link", { name: /Open Proctored Test/i })
      .first()
      .click();

    // Verify Start button is strictly blocked before completing readiness + consent gates
    const startBtn = page.getByRole("button", { name: "Start Proctored Test" });
    await expect(startBtn).toBeDisabled();

    await page.getByRole("button", { name: "Verify Cam/Mic" }).click();
    await expect(page.getByText("Ready").first()).toBeVisible();
    await page.getByRole("button", { name: "Share Screen" }).click();
    await page.getByRole("button", { name: "Capture ID Photo" }).click();
    await expect(page.getByText("Verified").first()).toBeVisible();

    const checkboxes = page.getByRole("checkbox");
    await checkboxes.nth(0).check();
    await checkboxes.nth(1).check();
    await expect(startBtn).toBeEnabled();
    await startBtn.click();

    // 4. Test unlocked: verify REC indicator + timer + Integrity 100/100 + select answers
    await expect(page.getByText(/REC · Proctoring Active/i)).toBeVisible({ timeout: 15000 });
    await expect(page.getByText(/Integrity: 100\/100/i)).toBeVisible();
    await page.screenshot({ path: "test-results/phase5-candidate-proctoring-desktop.png" });

    // Answer question 1
    await page.getByRole("button", { name: /^A\b/i }).first().click();

    // Trigger 3 violations (copy/paste or visibilitychange) -> Strike 1, Strike 2, Strike 3 Freeze!
    for (let strike = 1; strike <= 3; strike++) {
      await page.evaluate(() => {
        const evt = new ClipboardEvent("copy", { bubbles: true, cancelable: true });
        document.dispatchEvent(evt);
      });
      if (strike < 3) {
        await expect(page.getByText(new RegExp(`\\(${strike}/3 strikes\\)`))).toBeVisible({
          timeout: 10000,
        });
      }
    }

    await expect(page.getByText(/Assessment Status: FROZEN/i)).toBeVisible({ timeout: 15000 });
    await page.evaluate(async () => {
      if (document.fullscreenElement && document.exitFullscreen) {
        await document.exitFullscreen().catch(() => undefined);
      }
    });
    await page.waitForTimeout(200);

    // Verify Phone responsiveness (390x844) on Candidate Aptitude room
    await page.setViewportSize({ width: 390, height: 844 });
    const phoneOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth
    );
    expect(phoneOverflow).toBe(false);

    // 5. Recruiter reviews Frozen test in /app/proctoring -> views evidence -> saves Valid decision
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("recruiter@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await page.getByRole("link", { name: /Proctoring Review/i }).click();
    await expect(page.getByRole("heading", { name: /Aptitude Reports & Flagged Reviews/i })).toBeVisible();

    const targetCard = page.getByRole("button", { name: new RegExp(quizTitle, "i") }).first();
    await expect(targetCard).toBeVisible({ timeout: 15000 });
    await targetCard.click();

    await page.getByRole("button", { name: /View Screenshot/i }).first().click();
    await expect(page.locator("img[alt*='Strike #1']")).toBeVisible({ timeout: 10000 });

    // Reject empty reason -> save Valid with reason
    await page.getByRole("button", { name: "Save Integrity Decision" }).click();
    await expect(page.getByRole("alert")).toContainText(/Written reason is mandatory/i);

    await page
      .getByLabel(/Written Reason/i)
      .fill("Playwright synthetic proctoring clip reviewed and cleared valid.");
    await page.getByRole("button", { name: "Save Integrity Decision" }).click();
    await expect(page.getByText(/Integrity decision 'VALID' saved/i)).toBeVisible({ timeout: 15000 });

    // Verify Tablet (768x1024) responsiveness on Proctoring Review
    await page.setViewportSize({ width: 768, height: 1024 });
    const tabletOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth
    );
    expect(tabletOverflow).toBe(false);
    await page.screenshot({ path: "test-results/phase5-proctoring-review-tablet.png", fullPage: true });

    expect(pageErrors, `Page errors: ${pageErrors.join(" | ")}`).toHaveLength(0);
    const unexpectedConsole = consoleErrors.filter((m) => !m.includes("409"));
    expect(
      unexpectedConsole,
      `Console errors: ${unexpectedConsole.join(" | ")}`
    ).toHaveLength(0);
  });
});
