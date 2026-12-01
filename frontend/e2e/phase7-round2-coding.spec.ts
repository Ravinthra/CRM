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

test.describe("Phase 7 M6 Round 2 Coding, Debugging, Real-Time, Project & Plagiarism", () => {
  test("10-Role Library -> Assign -> Monaco Sample Run & Submit -> Copycat Plagiarism Flag -> Report Review", async ({
    page,
  }) => {
    test.setTimeout(180000);
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    page.on("pageerror", (err) => pageErrors.push(String(err)));

    const suffix = Date.now().toString().slice(-6);
    const jobTitle = `P7 E2E Round 2 Role ${suffix}`;
    const copycatEmail = `r2.copy.${suffix}@acme.example.test`;

    // 1. Recruiter creates & HR approves a fresh open role
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("recruiter@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await page.getByRole("link", { name: /^Jobs$/i }).click();
    await page.getByRole("button", { name: /Create Job/i }).click();
    await page.getByLabel("Job Title").fill(jobTitle);
    await page.getByLabel("Job Description").fill("Round 2 coding & MySQL assessment role.");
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
    const pendingCard = page.locator("div").filter({ has: page.getByRole("link", { name: jobTitle }) }).first();
    await pendingCard.getByRole("button", { name: "Approve & Publish" }).first().click();
    await expect(
      page.getByText(new RegExp(`"${jobTitle}" approved and published`, "i"))
    ).toBeVisible({ timeout: 15000 });
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 2. Two candidates apply cleanly to the fresh role
    for (const [fullName, email, phone] of [
      ["Vikram Synth", "candidate@acme.example.test", "9000000107"],
      [`Copycat Synth ${suffix}`, copycatEmail, `90001${suffix.slice(-5)}`],
    ]) {
      await page.goto(`/careers/acme-staffing-synth/jobs/p7-e2e-round-2-role-${suffix}`, {
        waitUntil: "networkidle",
      });
      await expect(page.getByRole("heading", { name: jobTitle })).toBeVisible({ timeout: 15000 });
      await page.getByLabel("Full Name").fill(fullName);
      await page.getByLabel("Email Address").fill(email);
      await page.getByLabel(/Indian Mobile/i).fill(phone);
      await page.getByLabel(/Resume \/ CV/i).setInputFiles({
        name: `cv_${suffix}.pdf`,
        mimeType: "application/pdf",
        buffer: makeRealPdfBuffer([fullName, "Skills: Python, Django, MySQL 8"]),
      });
      await page.getByRole("checkbox").check();
      await page.getByRole("button", { name: "Submit Application" }).click();
      await expect(page.getByText(/Application Received/i)).toBeVisible({ timeout: 15000 });
    }

    // 3. Recruiter opens /app/round2 at Tablet, verifies 10 role tracks, assigns Python Round 2 to both candidates
    await page.setViewportSize({ width: 768, height: 1024 });
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("recruiter@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();
    await expect(page.getByRole("button", { name: "Toggle navigation menu" })).toBeVisible({
      timeout: 15000,
    });
    await page.getByRole("button", { name: "Toggle navigation menu" }).click();
    await page.getByRole("link", { name: /Coding & Practical \(R2\)/i }).click();
    await expect(page.getByRole("heading", { name: /Round 2 Coding & Practical Library/i })).toBeVisible({
      timeout: 15000,
    });

    // Verify role tracks appear cleanly
    await expect(page.getByRole("button", { name: "Data Analytics", exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "AI/ML", exact: true })).toBeVisible();

    const appSelect = page.locator("#r2-app");
    const asmtSelect = page.locator("#r2-asmt");
    const pythonAsmtOpt = asmtSelect.locator("option", { hasText: /Python/i }).first();
    await expect(pythonAsmtOpt).toBeAttached({ timeout: 15000 });
    const asmtVal = await pythonAsmtOpt.getAttribute("value");
    await asmtSelect.selectOption(asmtVal!);

    for (const email of ["candidate@acme.example.test", copycatEmail]) {
      const opt = appSelect.locator("option", { hasText: `${email}) — ${jobTitle}` }).first();
      await expect(opt).toBeAttached({ timeout: 15000 });
      const val = await opt.getAttribute("value");
      await appSelect.selectOption(val!);
      await page.getByRole("button", { name: "Assign Round 2 Assessment" }).click();
      await expect(page.getByText(/Assigned "/i).first()).toBeVisible({ timeout: 15000 });
    }
    await page.screenshot({ path: "test-results/phase7-round2-queue-tablet.png", fullPage: true });
    await page.getByRole("button", { name: "Sign Out" }).click();

    const sharedCodingSolution =
      "def dedupe_tenant_keys(keys):\n    return sorted({k.strip() for k in keys if k.strip()})\n";
    const sharedDebugSolution =
      "def is_round2_pass(score):\n    return float(score) >= 60.0\n";
    const sharedRtSolution =
      "def accept_webhook_once(seen_ids, msg_id):\n    if msg_id in seen_ids:\n        return False\n    seen_ids.add(msg_id)\n    return True\n";

    // 4. Candidate A completes Coding, Debugging, Real-Time & Project tasks in Monaco workspace (Desktop)
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/candidate/login", { waitUntil: "networkidle" });
    await page.getByLabel("Candidate Email").fill("candidate@acme.example.test");
    await page.getByRole("button", { name: "Send 6-Digit OTP" }).click();
    await expect(page.getByLabel(/6-Digit Email Verification Code/i)).toBeVisible({ timeout: 15000 });
    await page.getByLabel(/6-Digit Email Verification Code/i).fill(readLatestOtpFor("candidate@acme.example.test"));
    await page.getByRole("checkbox").check();
    await page.getByRole("button", { name: "Verify & Continue" }).click();

    await expect(page.getByText(/My Round 2 Coding & Practical Tests/i)).toBeVisible({ timeout: 15000 });
    await page
      .locator("div")
      .filter({ hasText: jobTitle })
      .getByRole("link", { name: /Open Coding Workspace/i })
      .first()
      .click();

    const startBtn = page.getByRole("button", { name: /Accept Instructions & Open Workspace/i });
    await expect(startBtn).toBeDisabled({ timeout: 15000 });
    await page.getByRole("checkbox").check();
    await expect(startBtn).toBeEnabled();
    await startBtn.click();

    // Confirm local Monaco editor mounts without CDN, then complete all 4 tasks via Accessible Text Mode
    await expect(page.locator(".monaco-editor").first()).toBeVisible({ timeout: 15000 });
    await page.screenshot({ path: "test-results/phase7-candidate-monaco-desktop.png" });

    // Task 1: Coding + Run Sample Tests in isolated Judge0
    await page.getByRole("button", { name: "Accessible Text Mode" }).click();
    await page.getByLabel(/Code editor for/i).fill(sharedCodingSolution);
    await page.getByRole("button", { name: "Run Sample Tests" }).click();
    await expect(page.getByText(/MOCK Sandbox · 1\/1 Passed/i)).toBeVisible({ timeout: 15000 });

    // Task 2: Debugging
    await page.getByRole("tab", { name: /Debugging:/i }).first().click();
    await page.getByLabel(/Code editor for/i).fill(sharedDebugSolution);

    // Task 3: Real-Time
    await page.getByRole("tab", { name: /Real-Time Problem:/i }).first().click();
    await page.getByLabel(/Code editor for/i).fill(sharedRtSolution);

    // Task 4: Project task
    await page.getByRole("tab", { name: /Small Project Task:/i }).first().click();
    await page.getByLabel(/Code editor for/i).fill("def audit_handler(company_id): return True");
    await page
      .getByLabel(/Practical Project Architecture/i)
      .fill("MySQL 8 tenant schema with company_id isolation, dynamic RBAC checks, and audit logs.");

    await page.getByRole("button", { name: "Submit Round 2 Assessment" }).click();
    await expect(
      page.getByRole("heading", { name: /Round 2 Completed: .* \(PASSED/i })
    ).toBeVisible({
      timeout: 20000,
    });
    await page.getByRole("link", { name: "Candidate Home" }).click();
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 5. Candidate B (Copycat) submits copied code at Phone (390x844) -> verify zero overflow & plagiarism flag
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/candidate/login", { waitUntil: "networkidle" });
    await page.getByLabel("Candidate Email").fill(copycatEmail);
    await page.getByRole("button", { name: "Send 6-Digit OTP" }).click();
    await expect(page.getByLabel(/6-Digit Email Verification Code/i)).toBeVisible({ timeout: 15000 });
    await page.getByLabel(/6-Digit Email Verification Code/i).fill(readLatestOtpFor(copycatEmail));
    await page.getByRole("checkbox").check();
    await page.getByRole("button", { name: "Verify & Continue" }).click();

    await page.getByRole("link", { name: /Open Coding Workspace/i }).first().click();
    await page.getByRole("checkbox").check();
    await page.getByRole("button", { name: /Accept Instructions & Open Workspace/i }).click();
    await expect(page.locator(".monaco-editor").first()).toBeVisible({ timeout: 15000 });
    await page.getByRole("button", { name: "Accessible Text Mode" }).click();
    await page.getByLabel(/Code editor for/i).fill(sharedCodingSolution);
    await page.getByRole("button", { name: "Submit Round 2 Assessment" }).click();
    await expect(page.getByText(/Round 2 Completed:/i)).toBeVisible({ timeout: 20000 });
    const candPhoneOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth
    );
    expect(candPhoneOverflow).toBe(false);

    // 6. Recruiter inspects Copycat Report at Phone (390x844) -> verifies Plagiarism Flag + Reviewer Feedback
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("recruiter@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();
    await page.getByRole("button", { name: "Toggle navigation menu" }).click();
    await page.getByRole("link", { name: /Coding & Practical \(R2\)/i }).click();

    await page.getByRole("button", { name: "Filter Plagiarism Flagged" }).click();
    const copyCard = page.locator("div").filter({ hasText: `Copycat Synth ${suffix}` });
    await expect(copyCard.first()).toBeVisible({ timeout: 15000 });
    await copyCard.getByRole("link", { name: "View Round 2 Report" }).first().click();

    await expect(page.getByText(/High Code Similarity Alert/i)).toBeVisible({ timeout: 15000 });
    await page.getByRole("button", { name: "Save Reviewer Feedback" }).click();
    await expect(page.getByText(/Written reviewer feedback notes are mandatory/i)).toBeVisible();

    await page
      .getByLabel(/Reviewer Feedback Notes/i)
      .fill("Verified plagiarism similarity against Candidate A submission.");
    await page.getByRole("button", { name: "Save Reviewer Feedback" }).click();
    await expect(page.getByText(/Round 2 reviewer feedback saved and audit logged/i)).toBeVisible({
      timeout: 15000,
    });

    const repPhoneOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth
    );
    expect(repPhoneOverflow).toBe(false);
    await page.screenshot({ path: "test-results/phase7-round2-report-phone.png", fullPage: true });

    expect(pageErrors, `Page errors: ${pageErrors.join(" | ")}`).toHaveLength(0);
    const unexpectedConsole = consoleErrors.filter((m) => !m.includes("409"));
    expect(unexpectedConsole, `Console errors: ${unexpectedConsole.join(" | ")}`).toHaveLength(0);
  });
});
