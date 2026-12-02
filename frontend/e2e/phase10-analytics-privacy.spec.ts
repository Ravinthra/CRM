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

test.describe("Phase 10 Dashboards, Reconciliation, Exports & DPDP Privacy Governance", () => {
  test("HR Manager Analytics/Costs/Exports/Retention + Management Read-Only + Client Scoped Analytics + Candidate DPDP Export/Deletion", async ({
    page,
  }) => {
    test.setTimeout(240000);
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    page.on("pageerror", (err) => pageErrors.push(String(err)));

    const suffix = Date.now().toString().slice(-6);
    const expenseDesc = `P10 LinkedIn Drive ${suffix}`;
    const dpdpCandName = `P10 DPDP Cand ${suffix}`;
    const dpdpCandEmail = `p10.dpdp.${suffix}@example.test`;
    const phoneBase = Number(suffix.slice(-5)) % 90000;
    const dpdpPhone = `90000${String(10200 + phoneBase).slice(-5)}`;
    const deletionReason = `P10 E2E verified DPDP erasure ${suffix}`;

    // 1. Desktop (1440x900): HR Manager reviews overview KPIs, Analytics, Costs, Reconciliation, Exports & Retention
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("hrmanager@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await expect(page.getByRole("link", { name: /Open Full Analytics Dashboard/i })).toBeVisible({
      timeout: 15000,
    });
    await page.getByRole("link", { name: /Open Full Analytics Dashboard/i }).click();

    await expect(page.getByRole("heading", { name: /Analytics, KPIs & Cost Reports/i })).toBeVisible({
      timeout: 15000,
    });
    await expect(page.getByText("Live Stage-Wise Hiring Funnel")).toBeVisible();
    await expect(page.getByText("Average Score per Round (%)")).toBeVisible();

    // Add Recruitment Expense
    await page.getByLabel(/Expense Description/i).fill(expenseDesc);
    await page.getByLabel(/Amount \(INR\)/i).fill("12000");
    await page.getByRole("button", { name: "Add Expense" }).click();
    await expect(page.getByText(/Recorded recruitment expense/i)).toBeVisible({ timeout: 15000 });
    await expect(page.getByText(expenseDesc)).toBeVisible({ timeout: 15000 });

    // Run SQL Reconciliation
    await page.getByRole("button", { name: "Run SQL Reconciliation" }).click();
    await expect(page.getByText(/Reconciled \(100% Match\)/i)).toBeVisible({ timeout: 15000 });

    // Export Excel (.xlsx)
    const [xlsxDownload] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: /Export Excel/i }).click(),
    ]);
    expect(xlsxDownload.suggestedFilename()).toMatch(/\.xlsx$/i);

    // Export PDF (.pdf)
    const [pdfDownload] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: /Export PDF/i }).click(),
    ]);
    expect(pdfDownload.suggestedFilename()).toMatch(/\.pdf$/i);

    // Trigger Daily Management Summary
    await page.getByRole("button", { name: "Send Daily Management Summary" }).click();
    await expect(page.getByText(/Daily Management KPI digest/i)).toBeVisible({ timeout: 15000 });

    await page.screenshot({ path: "test-results/phase10-analytics-desktop.png", fullPage: true });
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 2. Tablet (768x1024): Read-Only Management views Analytics (zero mutation buttons) & checks responsive layout
    await page.setViewportSize({ width: 768, height: 1024 });
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("management@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await page.getByRole("button", { name: "Toggle navigation menu" }).click();
    await page.getByRole("link", { name: "Analytics & Reports" }).click();
    await expect(page.getByRole("heading", { name: /Analytics, KPIs & Cost Reports/i })).toBeVisible({
      timeout: 15000,
    });
    await expect(page.getByRole("button", { name: "Add Expense" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Send Daily Management Summary" })).toHaveCount(0);

    await page.getByRole("button", { name: "Apply Filters" }).click();
    await expect(page.getByText("Top Candidate Sources")).toBeVisible();

    const tabletOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth
    );
    expect(tabletOverflow).toBe(false);
    await page.screenshot({ path: "test-results/phase10-management-tablet.png", fullPage: true });
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 3. Desktop (1440x900): Client Portal displays Agency-Scoped Analytics
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/client/login", { waitUntil: "networkidle" });
    await page.getByLabel("Client Email").fill("client@acme.example.test");
    await page.getByRole("button", { name: "Send 6-Digit OTP" }).click();
    await expect(page.getByLabel(/6-Digit Email Verification Code/i)).toBeVisible({ timeout: 15000 });
    await page
      .getByLabel(/6-Digit Email Verification Code/i)
      .fill(readLatestOtpFor("client@acme.example.test"));
    await page.getByRole("button", { name: "Verify & Enter" }).click();

    await expect(page.getByText("Agency Hiring Analytics")).toBeVisible({ timeout: 15000 });
    await expect(page.getByText("Agency Scope Only")).toBeVisible();
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 4. Phone (390x844): Synthetic Candidate applies, exports DPDP JSON, requests deletion, verified by Admin
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/careers/acme-staffing-synth", { waitUntil: "networkidle" });
    await page.getByRole("link", { name: /View Details & Apply/i }).first().click();

    await page.getByLabel("Full Name").fill(dpdpCandName);
    await page.getByLabel("Email Address").fill(dpdpCandEmail);
    await page.getByLabel(/Indian Mobile/i).fill(dpdpPhone);
    await page.getByLabel(/Resume \/ CV/i).setInputFiles({
      name: `dpdp_cand_${suffix}.pdf`,
      mimeType: "application/pdf",
      buffer: makePdfBuffer([dpdpCandName, "Skills: Python Django MySQL 8", "Experience: 4 years"]),
    });
    await page.getByRole("checkbox").check();
    await page.getByRole("button", { name: "Submit Application" }).click();
    await expect(page.getByText("Application Received")).toBeVisible({ timeout: 15000 });

    await page.goto("/candidate/login", { waitUntil: "networkidle" });
    await page.getByLabel("Candidate Email").fill(dpdpCandEmail);
    await page.getByRole("button", { name: "Send 6-Digit OTP" }).click();
    await expect(page.getByLabel(/6-Digit Email Verification Code/i)).toBeVisible({ timeout: 15000 });
    await page
      .getByLabel(/6-Digit Email Verification Code/i)
      .fill(readLatestOtpFor(dpdpCandEmail));
    await page.getByRole("checkbox").check();
    await page.getByRole("button", { name: "Verify & Continue" }).click();

    await expect(
      page.getByRole("button", { name: /Download My Personal Data \(JSON\)/i })
    ).toBeVisible({ timeout: 15000 });

    const [dpdpDownload] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: /Download My Personal Data \(JSON\)/i }).click(),
    ]);
    expect(dpdpDownload.suggestedFilename()).toBe("dpdp-personal-data.json");
    const exportPath = await dpdpDownload.path();
    if (exportPath) {
      const jsonText = fs.readFileSync(exportPath, "utf-8");
      expect(jsonText).toContain(dpdpCandEmail);
    }

    await page.getByRole("button", { name: /Request Account & Data Deletion/i }).click();
    await page
      .getByLabel(/I confirm permanent anonymization and deletion/i)
      .check();
    await page.getByLabel(/Written Reason/i).fill(deletionReason);

    const phoneOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth
    );
    expect(phoneOverflow).toBe(false);
    await page.screenshot({ path: "test-results/phase10-candidate-dpdp-phone.png", fullPage: true });

    await page.getByRole("button", { name: /Confirm & Delete My Data/i }).click();
    await expect(page).toHaveURL(/\/candidate\/login/, { timeout: 15000 });

    // 5. Desktop (1440x900): Admin verifies anonymized DPDP erasure ledger & runs retention media purge
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("admin@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await page.getByRole("link", { name: /Privacy & Retention/i }).click();
    await expect(
      page.getByRole("heading", { name: /DPDP Act 2023 Privacy & Retention Governance/i })
    ).toBeVisible({ timeout: 15000 });
    await expect(page.getByText(deletionReason)).toBeVisible({ timeout: 15000 });
    await expect(page.getByText(dpdpCandEmail)).toHaveCount(0);

    await page.getByRole("button", { name: "Run Retention Media Purge" }).click();
    await expect(page.getByText(/Retention purge finished/i)).toBeVisible({ timeout: 15000 });
    await page.screenshot({ path: "test-results/phase10-privacy-desktop.png", fullPage: true });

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
