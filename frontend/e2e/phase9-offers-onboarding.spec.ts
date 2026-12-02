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

// Valid 1x1 transparent PNG signature + chunks for bank cheque upload
const MINIMAL_PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=",
  "base64"
);

test.describe("Phase 9 M7 Offers, Email OTP Acceptance & 7-Doc Onboarding", () => {
  test("Offer Draft -> HR Approval -> PDF -> Client Summary -> OTP Accept/Decline -> 7-Doc Rejection & Re-upload -> Joined", async ({
    page,
  }) => {
    test.setTimeout(300000);
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    page.on("pageerror", (err) => pageErrors.push(String(err)));

    const suffix = Date.now().toString().slice(-6);
    const jobTitle = `P9 Agency Offer Role ${suffix}`;
    const acceptName = `Priya Accept ${suffix}`;
    const acceptEmail = `p9.accept.${suffix}@example.test`;
    const declineName = `Arun Decline ${suffix}`;
    const declineEmail = `p9.decline.${suffix}@example.test`;

    // 1. Client raises Agency Job Request
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/client/login", { waitUntil: "networkidle" });
    await page.getByLabel("Client Email").fill("client@acme.example.test");
    await page.getByRole("button", { name: "Send 6-Digit OTP" }).click();
    await expect(page.getByLabel(/6-Digit Email Verification Code/i)).toBeVisible({ timeout: 15000 });
    await page
      .getByLabel(/6-Digit Email Verification Code/i)
      .fill(readLatestOtpFor("client@acme.example.test"));
    await page.getByRole("button", { name: "Verify & Enter" }).click();
    await expect(page.getByText("Raise Job Requisition Request")).toBeVisible({ timeout: 15000 });

    await page.getByLabel("Job Title").fill(jobTitle);
    await page
      .getByLabel(/Role Description/i)
      .fill("Full-stack engineer mandate for Phase 9 offer and onboarding E2E.");
    await page.getByRole("button", { name: "Submit Job Request" }).click();
    await expect(page.getByText(new RegExp(`"${jobTitle}" submitted`, "i"))).toBeVisible({
      timeout: 15000,
    });
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 2. Recruiter converts Request -> Agency Job; Client approves & publishes
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("recruiter@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await page.getByRole("link", { name: "HR & Client Decisions", exact: true }).click();
    const reqCard = page.locator("div").filter({ hasText: jobTitle }).first();
    await expect(reqCard).toBeVisible({ timeout: 15000 });
    await reqCard.getByRole("button", { name: "Convert to Agency Job" }).first().click();
    await expect(page.getByText(/Converted client request to agency job/i)).toBeVisible({
      timeout: 15000,
    });
    await page.getByRole("button", { name: "Sign Out" }).click();

    await page.goto("/client/login", { waitUntil: "networkidle" });
    await page.getByLabel("Client Email").fill("client@acme.example.test");
    await page.getByRole("button", { name: "Send 6-Digit OTP" }).click();
    await expect(page.getByLabel(/6-Digit Email Verification Code/i)).toBeVisible({ timeout: 15000 });
    await page
      .getByLabel(/6-Digit Email Verification Code/i)
      .fill(readLatestOtpFor("client@acme.example.test"));
    await page.getByRole("button", { name: "Verify & Enter" }).click();
    await page
      .locator("div")
      .filter({ hasText: jobTitle })
      .filter({ has: page.getByRole("button", { name: "Approve Job Post" }) })
      .last()
      .getByRole("button", { name: "Approve Job Post" })
      .click();
    await expect(page.getByText(/approved and published/i)).toBeVisible({ timeout: 15000 });
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 3. Two synthetic candidates apply on the Career Page
    const phoneBase = Number(suffix.slice(-5)) % 90000;
    const phone1 = `90000${String(10000 + phoneBase).slice(-5)}`;
    const phone2 = `90000${String(10002 + phoneBase).slice(-5)}`;
    for (const [name, email, phone] of [
      [acceptName, acceptEmail, phone1],
      [declineName, declineEmail, phone2],
    ]) {
      await page.goto("/careers/acme-staffing-synth", { waitUntil: "networkidle" });
      await page
        .locator("div")
        .filter({ hasText: jobTitle })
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

    // 4. HR Manager marks both candidates Selected so pipeline transitions cleanly to Offers
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("hrmanager@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    for (const candName of [acceptName, declineName]) {
      await page.getByRole("link", { name: "HR & Client Decisions", exact: true }).click();
      await page
        .locator("tr")
        .filter({ hasText: candName })
        .getByRole("link", { name: "Open HR Dossier" })
        .first()
        .click();
      await page
        .getByLabel(/HR Interview Feedback Notes/i)
        .fill("Strong system design, culture fit, and INR band alignment.");
      await page
        .getByLabel(/Written Decision Reason/i)
        .fill("Selected for formal offer release.");
      await page.getByRole("button", { name: "Save HR Decision" }).click();
      await expect(page.getByText("Status: selected")).toBeVisible({ timeout: 15000 });
    }
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 5. Recruiter drafts Offer 1 for acceptName & submits for HR Approval (cannot approve!)
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("recruiter@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await page.getByRole("link", { name: /^Offers$/i }).click();
    await expect(page.getByRole("button", { name: /Approve & Send Offer/i })).toHaveCount(0);
    await page.getByRole("button", { name: "Draft Offer Letter" }).click();

    const appSelect1 = page.getByLabel("Candidate Application");
    const opt1 = await appSelect1
      .locator("option")
      .filter({ hasText: acceptName })
      .first()
      .getAttribute("value");
    await appSelect1.selectOption(opt1!);
    await page.getByLabel("Designation").fill("Senior Platform Engineer");
    await page.getByRole("button", { name: "Create Encrypted Offer Draft" }).click();
    await expect(page.getByText(new RegExp(`Draft offer created for ${acceptName}`, "i"))).toBeVisible({
      timeout: 15000,
    });
    await page.getByRole("button", { name: "Submit for HR Approval" }).click();
    await expect(page.getByText("Status: pending_approval")).toBeVisible({ timeout: 15000 });
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 6. HR Manager approves & sends Offer 1, verifies PDF Download, and creates/sends Offer 2
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("hrmanager@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await page.getByRole("link", { name: /^Offers$/i }).click();
    await page.getByRole("button", { name: new RegExp(acceptName) }).first().click();
    await page.getByRole("button", { name: /Approve & Send Offer/i }).click();
    await expect(page.getByText(/dispatched to Candidate Portal/i)).toBeVisible({ timeout: 15000 });

    const [pdfDl] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: /Download Offer PDF/i }).click(),
    ]);
    expect(pdfDl.suggestedFilename()).toMatch(/\.pdf$/);

    // Also draft + approve + send Offer 2 for declineName
    await page.getByRole("button", { name: "Draft Offer Letter" }).click();
    const appSelect2 = page.getByLabel("Candidate Application");
    const opt2 = await appSelect2
      .locator("option")
      .filter({ hasText: declineName })
      .first()
      .getAttribute("value");
    await appSelect2.selectOption(opt2!);
    await page.getByLabel("Designation").fill("Lead Reliability Engineer");
    await page.getByRole("button", { name: "Create Encrypted Offer Draft" }).click();
    await expect(page.getByText(new RegExp(`Draft offer created for ${declineName}`, "i"))).toBeVisible({
      timeout: 15000,
    });
    await page.getByRole("button", { name: /Approve & Send Offer/i }).click();
    await expect(page.getByText(/dispatched to Candidate Portal/i)).toBeVisible({ timeout: 15000 });

    await page.screenshot({ path: "test-results/phase9-offers-desktop.png", fullPage: true });
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 7. Client sees read-only Agency Offers without salary CTC or personal IP
    await page.goto("/client/login", { waitUntil: "networkidle" });
    await page.getByLabel("Client Email").fill("client@acme.example.test");
    await page.getByRole("button", { name: "Send 6-Digit OTP" }).click();
    await expect(page.getByLabel(/6-Digit Email Verification Code/i)).toBeVisible({ timeout: 15000 });
    await page
      .getByLabel(/6-Digit Email Verification Code/i)
      .fill(readLatestOtpFor("client@acme.example.test"));
    await page.getByRole("button", { name: "Verify & Enter" }).click();

    const offersSection = page
      .locator("div.shadow-card")
      .filter({ has: page.getByRole("heading", { name: /Agency Offers & Joining Updates/i }) })
      .first();
    await expect(offersSection).toBeVisible({ timeout: 15000 });
    await expect(offersSection.getByText(acceptName).first()).toBeVisible();
    await expect(offersSection.getByText("24,00,000")).toHaveCount(0);
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 8. Candidate 2 declines Offer via Email OTP (written reason mandatory)
    await page.goto("/candidate/login", { waitUntil: "networkidle" });
    await page.getByLabel("Candidate Email").fill(declineEmail);
    await page.getByRole("button", { name: "Send 6-Digit OTP" }).click();
    await expect(page.getByLabel(/6-Digit Email Verification Code/i)).toBeVisible({ timeout: 15000 });
    await page
      .getByLabel(/6-Digit Email Verification Code/i)
      .fill(readLatestOtpFor(declineEmail));
    await page.getByLabel(/India DPDP Act 2023/i).check();
    await page.getByRole("button", { name: "Verify & Continue" }).click();

    await page.getByRole("link", { name: /Open Offers & Onboarding/i }).click();
    await expect(page.getByText("Lead Reliability Engineer").first()).toBeVisible({
      timeout: 15000,
    });
    await page.getByRole("button", { name: "Request Email OTP" }).first().click();
    await expect(page.getByText(/Check your email inbox/i)).toBeVisible({ timeout: 15000 });
    const declineOtp = readLatestOtpFor(declineEmail);
    await page.getByPlaceholder("6-digit OTP").first().fill(declineOtp);
    await page.getByRole("button", { name: "Decline Offer" }).first().click();
    await page.getByRole("button", { name: "Confirm Decline with OTP" }).first().click();
    await expect(page.getByRole("alert")).toContainText(/written reason/i);

    await page
      .getByLabel(/Written Reason for Declining Offer/i)
      .first()
      .fill("Accepted competing remote role.");
    await page.getByRole("button", { name: "Confirm Decline with OTP" }).first().click();
    await expect(page.getByText(/Offer declined and recorded/i)).toBeVisible({ timeout: 15000 });
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 9. Candidate 1 accepts Offer via Email OTP on Phone (390x844) & uploads ID + Bank Proof
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/candidate/login", { waitUntil: "networkidle" });
    await page.getByLabel("Candidate Email").fill(acceptEmail);
    await page.getByRole("button", { name: "Send 6-Digit OTP" }).click();
    await expect(page.getByLabel(/6-Digit Email Verification Code/i)).toBeVisible({ timeout: 15000 });
    await page
      .getByLabel(/6-Digit Email Verification Code/i)
      .fill(readLatestOtpFor(acceptEmail));
    await page.getByLabel(/India DPDP Act 2023/i).check();
    await page.getByRole("button", { name: "Verify & Continue" }).click();

    await page.getByRole("link", { name: /Open Offers & Onboarding/i }).click();
    await expect(page.getByText("Senior Platform Engineer").first()).toBeVisible({
      timeout: 15000,
    });

    const [candPdfDl] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: "Download Offer PDF" }).first().click(),
    ]);
    expect(candPdfDl.suggestedFilename()).toMatch(/\.pdf$/);

    await page.getByRole("button", { name: "Request Email OTP" }).first().click();
    await expect(page.getByText(/Check your email inbox/i)).toBeVisible({ timeout: 15000 });
    await page.getByPlaceholder("6-digit OTP").first().fill(readLatestOtpFor(acceptEmail));
    await page.getByRole("button", { name: "Accept Offer with OTP" }).first().click();
    await expect(page.getByText(/Offer accepted cleanly/i)).toBeVisible({ timeout: 15000 });

    // Upload Government ID Proof + PAN ref & Bank Cancelled Cheque PNG + A/C ref
    await page.getByLabel(/Choose file for Government ID Proof/i).setInputFiles({
      name: "gov-id-blurry.pdf",
      mimeType: "application/pdf",
      buffer: makePdfBuffer(["Synthetic PAN Proof", acceptName]),
    });
    await page.getByLabel(/Reference ID or bank number for Government ID Proof/i).fill("ABCDE1234F");
    await page
      .locator("div.bg-canvas.p-3")
      .filter({ has: page.getByLabel(/Choose file for Government ID Proof/i) })
      .getByRole("button", { name: "Upload Document" })
      .click();
    await expect(page.getByText(/Government ID Proof uploaded cleanly/i)).toBeVisible({
      timeout: 15000,
    });

    await page.getByLabel(/Choose file for Bank Account & Cancelled Cheque/i).setInputFiles({
      name: "cancelled-cheque.png",
      mimeType: "image/png",
      buffer: MINIMAL_PNG,
    });
    await page
      .getByLabel(/Reference ID or bank number for Bank Account & Cancelled Cheque/i)
      .fill("HDFC000123456789");
    await page
      .locator("div.bg-canvas.p-3")
      .filter({ has: page.getByLabel(/Choose file for Bank Account & Cancelled Cheque/i) })
      .getByRole("button", { name: "Upload Document" })
      .click();
    await expect(page.getByText(/Saved Ref: \*{12}6789/)).toBeVisible({ timeout: 15000 });

    const mobileOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth
    );
    expect(mobileOverflow).toBe(false);
    await page.screenshot({ path: "test-results/phase9-candidate-offer-mobile.png", fullPage: true });
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 10. HR Manager (Tablet 768x1024): checks Next-Best Candidates + rejects ID with reason
    await page.setViewportSize({ width: 768, height: 1024 });
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("hrmanager@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await page.getByRole("button", { name: "Toggle navigation menu" }).click();
    await page.getByRole("link", { name: /^Offers$/i }).click();
    await page.getByRole("button", { name: new RegExp(declineName) }).first().click();
    await page.getByRole("button", { name: /Load Next-Best Candidates/i }).click();
    await expect(page.getByText(/Loaded \d+ ranked backup candidate/i)).toBeVisible({
      timeout: 15000,
    });

    await page.getByRole("button", { name: "Toggle navigation menu" }).click();
    await page.getByRole("link", { name: /^Onboarding$/i }).click();
    await page.getByRole("button", { name: new RegExp(acceptName) }).first().click();
    await expect(page.getByText(/\*{12}6789/)).toBeVisible({ timeout: 15000 });

    const idDocCard = page
      .locator("div.bg-canvas.p-3")
      .filter({ has: page.getByLabel(/Verification or rejection reason for Government ID Proof/i) })
      .first();
    await idDocCard.getByRole("button", { name: "Reject" }).click();
    await expect(page.getByRole("alert")).toContainText(/Written rejection reason is mandatory/i);

    await page
      .getByLabel(/Verification or rejection reason for Government ID Proof/i)
      .fill("Cropped top corner of PAN card");
    await idDocCard.getByRole("button", { name: "Reject" }).click();
    await expect(page.getByText(/Government ID Proof marked rejected/i)).toBeVisible({
      timeout: 15000,
    });

    const bankDocCard = page
      .locator("div.bg-canvas.p-3")
      .filter({
        has: page.getByLabel(/Verification or rejection reason for Bank Account & Cancelled Cheque/i),
      })
      .first();
    await bankDocCard.getByRole("button", { name: "Verify" }).click();
    await expect(page.getByText(/Bank Account & Cancelled Cheque marked verified/i)).toBeVisible({
      timeout: 15000,
    });

    const tabletOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth
    );
    expect(tabletOverflow).toBe(false);
    await page.screenshot({ path: "test-results/phase9-onboarding-tablet.png", fullPage: true });
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 11. Candidate re-uploads rejected ID proof
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/candidate/login", { waitUntil: "networkidle" });
    await page.getByLabel("Candidate Email").fill(acceptEmail);
    await page.getByRole("button", { name: "Send 6-Digit OTP" }).click();
    await expect(page.getByLabel(/6-Digit Email Verification Code/i)).toBeVisible({ timeout: 15000 });
    await page
      .getByLabel(/6-Digit Email Verification Code/i)
      .fill(readLatestOtpFor(acceptEmail));
    await page.getByLabel(/India DPDP Act 2023/i).check();
    await page.getByRole("button", { name: "Verify & Continue" }).click();

    await page.getByRole("link", { name: /Open Offers & Onboarding/i }).click();
    await expect(page.getByText(/Cropped top corner of PAN card/i)).toBeVisible({ timeout: 15000 });
    await page.getByLabel(/Choose file for Government ID Proof/i).setInputFiles({
      name: "gov-id-clear.pdf",
      mimeType: "application/pdf",
      buffer: makePdfBuffer(["Synthetic PAN Clear", acceptName]),
    });
    await page.getByRole("button", { name: "Re-upload Document" }).click();
    await expect(page.getByText(/Government ID Proof uploaded cleanly/i)).toBeVisible({
      timeout: 15000,
    });
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 12. HR Manager downloads & verifies re-uploaded doc, and confirms JOINED
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("hrmanager@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await page.getByRole("link", { name: /^Onboarding$/i }).click();
    await page.getByRole("button", { name: new RegExp(acceptName) }).first().click();

    const finalIdCard = page
      .locator("div.bg-canvas.p-3")
      .filter({ has: page.getByLabel(/Verification or rejection reason for Government ID Proof/i) })
      .first();
    const [docDl] = await Promise.all([
      page.waitForEvent("download"),
      finalIdCard.getByRole("button", { name: "Download" }).click(),
    ]);
    expect(docDl.suggestedFilename()).toContain("gov-id-clear.pdf");

    await finalIdCard.getByRole("button", { name: "Verify" }).click();
    await expect(page.getByText(/Government ID Proof marked verified/i)).toBeVisible({
      timeout: 15000,
    });

    await page.getByLabel(/Joining Verification \/ Day-1 Notes/i).fill("Joined cleanly on Day 1.");
    await page.getByRole("button", { name: "Confirm Joined" }).click();
    await expect(page.getByText(new RegExp(`${acceptName} confirmed JOINED`, "i"))).toBeVisible({
      timeout: 15000,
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
