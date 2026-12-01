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

function makePdfBuffer(lines: string[]): Buffer {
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

test.describe("Phase 8 M7 Client Portal, Sharing, Hire Confidence & HR Decision", () => {
  test("Client Job Request -> Convert -> Approve -> Share One Candidate -> Client Approve -> Hire Confidence -> HR Manager Decision", async ({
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
    const reqTitle = `P8 Agency Mandate ${suffix}`;
    const sharedCandName = `Ananya Shared ${suffix}`;
    const sharedCandEmail = `p8.shared.${suffix}@example.test`;
    const privateCandName = `Rohan Unshared ${suffix}`;
    const privateCandEmail = `p8.private.${suffix}@example.test`;

    // 1. Client logs into isolated Client Portal and raises a Job Request
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/client/login", { waitUntil: "networkidle" });
    await page.getByLabel("Client Email").fill("client@acme.example.test");
    await page.getByRole("button", { name: "Send 6-Digit OTP" }).click();
    await expect(page.getByLabel(/6-Digit Email Verification Code/i)).toBeVisible({ timeout: 15000 });
    await page.getByLabel(/6-Digit Email Verification Code/i).fill(
      readLatestOtpFor("client@acme.example.test")
    );
    await page.getByRole("button", { name: "Verify & Enter" }).click();

    await expect(page.getByText("Raise Job Requisition Request")).toBeVisible({ timeout: 15000 });
    await page.getByLabel("Job Title").fill(reqTitle);
    await page.getByLabel(/Role Description/i).fill(
      "Agency mandate for multi-tenant Django API lead with MySQL 8 expertise."
    );
    await page.getByRole("button", { name: "Submit Job Request" }).click();
    await expect(page.getByText(new RegExp(`"${reqTitle}" submitted`, "i"))).toBeVisible({
      timeout: 15000,
    });
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 2. Recruiter logs in and converts Client Job Request into Agency Job (Pending Approval)
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("recruiter@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await page.getByRole("link", { name: /HR & Client Decisions/i }).click();
    const reqCard = page.locator("div").filter({ hasText: reqTitle }).first();
    await expect(reqCard).toBeVisible({ timeout: 15000 });
    await reqCard.getByRole("button", { name: "Convert to Agency Job" }).first().click();
    await expect(page.getByText(/Converted client request to agency job/i)).toBeVisible({
      timeout: 15000,
    });
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 3. Client approves the pending Agency Job so it publishes to the career page
    await page.goto("/client/login", { waitUntil: "networkidle" });
    await page.getByLabel("Client Email").fill("client@acme.example.test");
    await page.getByRole("button", { name: "Send 6-Digit OTP" }).click();
    await expect(page.getByLabel(/6-Digit Email Verification Code/i)).toBeVisible({ timeout: 15000 });
    await page.getByLabel(/6-Digit Email Verification Code/i).fill(
      readLatestOtpFor("client@acme.example.test")
    );
    await page.getByRole("button", { name: "Verify & Enter" }).click();

    const agencyJobRow = page
      .locator("div")
      .filter({ hasText: reqTitle })
      .filter({ has: page.getByRole("button", { name: "Approve Job Post" }) })
      .last();
    await agencyJobRow.getByRole("button", { name: "Approve Job Post" }).click();
    await expect(page.getByText(/approved and published/i)).toBeVisible({ timeout: 15000 });
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 4. Two candidates apply to the published Agency Job (unique synthetic +9190000xxxxx numbers)
    const phoneBase = Number(suffix.slice(-5)) % 90000;
    const sharedPhone = `90000${String(10000 + phoneBase).slice(-5)}`;
    const privatePhone = `90000${String(10001 + phoneBase).slice(-5)}`;
    for (const [name, email, phone] of [
      [sharedCandName, sharedCandEmail, sharedPhone],
      [privateCandName, privateCandEmail, privatePhone],
    ]) {
      await page.goto("/careers/acme-staffing-synth", { waitUntil: "networkidle" });
      await page
        .locator("div")
        .filter({ hasText: reqTitle })
        .getByRole("link", { name: /View Details & Apply/i })
        .first()
        .click();
      await page.getByLabel("Full Name").fill(name);
      await page.getByLabel("Email Address").fill(email);
      await page.getByLabel(/Indian Mobile/i).fill(phone);
      await page.getByLabel(/Resume \/ CV/i).setInputFiles({
        name: `${name.replace(/\s+/g, "_")}.pdf`,
        mimeType: "application/pdf",
        buffer: makePdfBuffer([name, "Skills: Python Django MySQL 8", "Experience: 6 years"]),
      });
      await page.getByRole("checkbox").check();
      await page.getByRole("button", { name: "Submit Application" }).click();
      await expect(page.getByText("Application Received")).toBeVisible({ timeout: 15000 });
    }

    // 5. Recruiter shares ONLY sharedCandName (leaving privateCandName unshared & recordings restricted)
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("recruiter@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await page.getByRole("link", { name: /HR & Client Decisions/i }).click();
    const shareSelect = page.getByLabel("Candidate Application").first();
    await expect(shareSelect).toContainText(sharedCandName, { timeout: 15000 });
    const sharedOptionVal = await shareSelect
      .locator("option")
      .filter({ hasText: sharedCandName })
      .first()
      .getAttribute("value");
    expect(sharedOptionVal).toBeTruthy();

    await shareSelect.selectOption(sharedOptionVal!);
    await page.getByLabel("Recruiter Shortlist Note").fill("Top candidate shortlisted for client.");
    await page.getByRole("button", { name: "Share with Client Portal" }).click();
    await expect(page.getByText(new RegExp(`Shared "${sharedCandName}"`, "i"))).toBeVisible({
      timeout: 15000,
    });

    // Recruiter verifies RBAC guard on HR Decision Dossier (no interviews.approve)
    await page
      .locator("tr")
      .filter({ hasText: sharedCandName })
      .getByRole("link", { name: "Open HR Dossier" })
      .first()
      .click();
    await expect(page.getByText(/Read-only for your current role/i)).toBeVisible({
      timeout: 15000,
    });
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 6. Client reviews on Tablet viewport (768x1024): verifies isolation, 403 recording gate, & approves
    await page.setViewportSize({ width: 768, height: 1024 });
    await page.goto("/client/login", { waitUntil: "networkidle" });
    await page.getByLabel("Client Email").fill("client@acme.example.test");
    await page.getByRole("button", { name: "Send 6-Digit OTP" }).click();
    await expect(page.getByLabel(/6-Digit Email Verification Code/i)).toBeVisible({ timeout: 15000 });
    await page.getByLabel(/6-Digit Email Verification Code/i).fill(
      readLatestOtpFor("client@acme.example.test")
    );
    await page.getByRole("button", { name: "Verify & Enter" }).click();

    await expect(page.getByText(sharedCandName).first()).toBeVisible({ timeout: 15000 });
    await page.getByRole("button", { name: new RegExp(sharedCandName) }).first().click();
    await expect(page.getByText(privateCandName)).toHaveCount(0);

    await page.getByRole("button", { name: "Check Permitted Recording" }).click();
    await expect(page.getByText(/Restricted \(403\)/i)).toBeVisible({ timeout: 15000 });

    await page.getByRole("button", { name: "Reject Candidate" }).click();
    await expect(page.getByRole("alert")).toContainText(/mandatory/i);

    await page
      .getByLabel(/Client Review Comment/i)
      .fill("Strong technical background. Approved for HR interview.");
    await page.getByRole("button", { name: "Approve for HR Interview" }).click();
    await expect(page.getByText(/App Status: client_approved/i)).toBeVisible({ timeout: 15000 });

    const tabletOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth
    );
    expect(tabletOverflow).toBe(false);
    await page.screenshot({ path: "test-results/phase8-client-tablet.png", fullPage: true });
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 7. HR Manager schedules HR Interview, generates Hire Confidence Report, and saves Selected decision
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("hrmanager@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await page.getByRole("link", { name: /HR & Client Decisions/i }).click();
    const hrSelect = page.getByLabel("Candidate Application").nth(1);
    const hrOptVal = await hrSelect
      .locator("option")
      .filter({ hasText: sharedCandName })
      .first()
      .getAttribute("value");
    await hrSelect.selectOption(hrOptVal!);
    await page.getByRole("button", { name: "Schedule HR Interview" }).click();
    await expect(page.getByText(/HR Interview scheduled/i)).toBeVisible({ timeout: 15000 });

    await page
      .locator("tr")
      .filter({ hasText: sharedCandName })
      .getByRole("link", { name: "Open HR Dossier" })
      .first()
      .click();

    await page.getByRole("button", { name: "Generate AI Hire Confidence" }).click();
    await expect(page.getByText(/AI Hire Confidence report generated/i)).toBeVisible({
      timeout: 15000,
    });
    await expect(page.getByText("Verified Strengths")).toBeVisible();

    // Mandatory feedback + reason enforcement in UI
    await page.getByRole("button", { name: "Save HR Decision" }).click();
    await expect(page.getByRole("alert")).toContainText(/mandatory/i);

    await page
      .getByLabel(/HR Interview Feedback Notes/i)
      .fill("Excellent ownership and team alignment during HR round.");
    await page
      .getByLabel(/Written Decision Reason/i)
      .fill("Client approved and passed all evaluation criteria within salary band.");
    await page.getByRole("button", { name: "Save HR Decision" }).click();
    await expect(page.getByText("Status: selected")).toBeVisible({ timeout: 15000 });
    await page.screenshot({ path: "test-results/phase8-hr-dossier-desktop.png", fullPage: true });

    // Phone responsiveness verification
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(300);
    const phoneOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth
    );
    expect(phoneOverflow).toBe(false);
    await page.screenshot({ path: "test-results/phase8-hr-phone.png", fullPage: true });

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
