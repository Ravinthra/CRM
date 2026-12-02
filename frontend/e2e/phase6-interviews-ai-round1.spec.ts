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

test.describe("Phase 6 M5 Scheduling, Slot Picker, Consent & AI Round 1", () => {
  test("Availability -> Invite -> Candidate Book & Reschedule Once -> Consent -> Follow-up -> Scorecard", async ({
    page,
  }) => {
    test.setTimeout(150000);
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    page.on("pageerror", (err) => pageErrors.push(String(err)));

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
          ctx.fillText("Synthetic Round 1 Video", 40, 90);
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
          // Ignore audio context restriction
        }
        return stream;
      };
      if (navigator.mediaDevices) {
        navigator.mediaDevices.getUserMedia = async () => makeSyntheticStream();
      }
    });

    const suffix = Date.now().toString().slice(-6);
    const jobTitle = `P6 E2E Round 1 Role ${suffix}`;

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
    await page.getByLabel("Job Description").fill("Build Django, DRF, MySQL 8, and Celery APIs.");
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

    // 2. Candidate applies on the fresh open job via Career Portal
    await page.goto("/careers/acme-staffing-synth", { waitUntil: "networkidle" });
    await expect(page.getByRole("heading", { name: jobTitle })).toBeVisible({ timeout: 15000 });
    await page.goto(`/careers/acme-staffing-synth/jobs/p6-e2e-round-1-role-${suffix}`, {
      waitUntil: "networkidle",
    });
    await expect(page.getByRole("heading", { name: jobTitle })).toBeVisible({ timeout: 15000 });
    await page.getByLabel("Full Name").fill("Kavya Synth");
    await page.getByLabel("Email Address").fill("candidate@acme.example.test");
    await page.getByLabel(/Indian Mobile/i).fill("9000000107");
    await page.getByLabel(/Resume \/ CV/i).setInputFiles({
      name: "kavya_p6.pdf",
      mimeType: "application/pdf",
      buffer: makeRealPdfBuffer([
        "Kavya Synth",
        "Skills: Python, Django, DRF, MySQL 8, Celery",
        "Experience: 5 years Backend Engineer",
      ]),
    });
    await page.getByRole("checkbox").check();
    await page.getByRole("button", { name: "Submit Application" }).click();
    await expect(page.getByText(/Application Received/i)).toBeVisible({ timeout: 15000 });

    // 3. Interviewer signs in at Tablet (768x1024), publishes two open availability slots
    await page.setViewportSize({ width: 768, height: 1024 });
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("interviewer@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await page.getByRole("button", { name: "Toggle navigation menu" }).click();
    await page.getByRole("link", { name: /Interviews \(Round 1\)/i }).click();
    await expect(page.getByRole("heading", { name: /Scheduling & AI Interviews/i })).toBeVisible();
    await page.getByRole("button", { name: /Availability Slots/i }).click();
    await page.getByRole("button", { name: "Publish Slot" }).click();
    await expect(page.getByText(/Interviewer availability slot published/i)).toBeVisible({
      timeout: 15000,
    });

    await page.getByLabel("Calendar Provider").selectOption("google_calendar");
    await page.getByRole("button", { name: "Publish Slot" }).click();
    await expect(page.getByText(/Interviewer availability slot published/i)).toBeVisible({
      timeout: 15000,
    });
    await page.screenshot({ path: "test-results/phase6-interviews-tablet.png", fullPage: true });
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 4. Recruiter invites candidate@acme.example.test for the new job (assigned to Arjun Synth)
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("recruiter@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await page.getByRole("link", { name: /Interviews \(Round 1\)/i }).click();
    const appOptVal = await page
      .getByLabel("Candidate Application")
      .locator("option", { hasText: jobTitle })
      .first()
      .getAttribute("value");
    expect(appOptVal).toBeTruthy();
    await page.getByLabel("Candidate Application").selectOption(appOptVal!);

    const ivTitle = `Round 1 AI E2E ${suffix}`;
    await page.getByLabel(/Interview Title/i).fill(ivTitle);

    const intOptVal = await page
      .getByLabel(/Assign Interviewer/i)
      .locator("option", { hasText: "Arjun Synth" })
      .first()
      .getAttribute("value");
    if (intOptVal) {
      await page.getByLabel(/Assign Interviewer/i).selectOption(intOptVal);
    }

    await page.getByRole("button", { name: "Create Round 1 Invite" }).click();
    await expect(page.getByText(/Round 1 slot-picker invite sent/i)).toBeVisible({
      timeout: 15000,
    });
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 5. Candidate signs in via Email OTP -> books slot -> reschedules once -> consents -> AI interview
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

    await expect(page.getByText(ivTitle, { exact: true })).toBeVisible({ timeout: 15000 });
    await page
      .locator("div.rounded-lg")
      .filter({ has: page.getByText(ivTitle, { exact: true }) })
      .getByRole("link", { name: /Choose Interview Slot|Open Interview Room/i })
      .first()
      .click();

    await page.getByRole("button", { name: "Book Selected Slot" }).click();
    await expect(page.getByText(/Round 1 slot booked cleanly/i)).toBeVisible({ timeout: 15000 });

    const slotOpts = page.locator("#cand-slot-select option");
    if ((await slotOpts.count()) > 0) {
      const nextSlot = await slotOpts.first().getAttribute("value");
      if (nextSlot) await page.locator("#cand-slot-select").selectOption(nextSlot);
      await page.getByRole("button", { name: /Reschedule Once/i }).click();
      await expect(page.getByText(/Reschedule limit reached \(1\/1 used\)/i)).toBeVisible({
        timeout: 15000,
      });
    }

    const startRoomBtn = page.getByRole("button", { name: "Start AI Round 1 Interview" });
    await expect(startRoomBtn).toBeDisabled();
    await page.getByRole("button", { name: /I agree/i }).click();
    await expect(startRoomBtn).toBeEnabled({ timeout: 10000 });
    await startRoomBtn.click();

    await expect(page.getByText(/REC · Recording Active/i)).toBeVisible({ timeout: 15000 });

    // Submit weak response on Q1 to trigger adaptive follow-up question
    await page.getByLabel(/Your Spoken \/ Written Answer/i).fill("Yes I used Python.");
    await page.getByRole("button", { name: "Submit Answer" }).click();
    await expect(page.getByText(/Adaptive Follow-up/i).first()).toBeVisible({ timeout: 15000 });
    await page.screenshot({ path: "test-results/phase6-candidate-interview-desktop.png" });

    const strongReply =
      "In Python and Django REST Framework, I build tenant-scoped APIs backed by MySQL 8 indexes, " +
      "transaction.atomic rollbacks, Celery idempotent retry queues, Redis caching for latency, " +
      "and pytest verification because reliability and security matter in production.";

    for (let step = 0; step < 12; step++) {
      const allDoneBanner = await page
        .getByText(/You have completed all .* Round 1 questions/i)
        .isVisible()
        .catch(() => false);
      if (allDoneBanner) break;
      const qHeading = page.getByRole("heading", { name: /Question \d+ of|All Questions Answered/i });
      const prevTitle = (await qHeading.textContent()) || "";
      await page.getByLabel(/Your Spoken \/ Written Answer/i).fill(strongReply);
      await page.getByRole("button", { name: "Submit Answer" }).click();
      await expect(qHeading).not.toHaveText(prevTitle, { timeout: 10000 });
    }

    await expect(page.getByText(/You have completed all .* Round 1 questions/i)).toBeVisible({
      timeout: 15000,
    });
    await page.getByRole("button", { name: /Finish & Generate Scorecard/i }).click();
    await expect(page.getByText(/PASSED \(>= 60%\)/i)).toBeVisible({ timeout: 20000 });
    await page.getByRole("link", { name: "Candidate Home" }).click();
    await page.getByRole("button", { name: "Sign Out" }).click();

    // 6. Interviewer signs in at Phone (390x844) -> checks Scorecard & saves Human Feedback
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("interviewer@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();
    await expect(page.getByText(/Welcome, Arjun Synth/i)).toBeVisible({ timeout: 15000 });

    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/app/interviews", { waitUntil: "networkidle" });
    await page
      .locator("div")
      .filter({ has: page.getByText(ivTitle) })
      .filter({ has: page.getByRole("link", { name: /Scorecard & Transcript/i }) })
      .last()
      .getByRole("link", { name: /Scorecard & Transcript/i })
      .click();

    await expect(page.getByText(/Round 1 AI Scorecard/i)).toBeVisible({ timeout: 15000 });
    await page
      .getByLabel(/Interviewer \/ HR Review Notes/i)
      .fill("Strong MySQL & Django architecture depth verified.");
    await page.getByRole("button", { name: "Save Reviewer Feedback" }).click();
    await expect(page.getByText(/Interviewer feedback saved and audited/i)).toBeVisible({
      timeout: 15000,
    });

    const phoneOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth
    );
    expect(phoneOverflow).toBe(false);
    await page.screenshot({ path: "test-results/phase6-scorecard-phone.png", fullPage: true });

    expect(pageErrors, `Page errors: ${pageErrors.join(" | ")}`).toHaveLength(0);
    const unexpectedConsole = consoleErrors.filter((m) => !m.includes("409"));
    expect(
      unexpectedConsole,
      `Console errors: ${unexpectedConsole.join(" | ")}`
    ).toHaveLength(0);
  });
});
