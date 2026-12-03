import { createHmac } from "node:crypto";

import { expect, test } from "@playwright/test";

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

test.describe("Phase 4 Multi-Language Chatbot & Staff Messaging Console", () => {
  test("Career chatbot EN/TA/HI intake + CV upload + privacy status check -> Staff Inbox handoff reply & WhatsApp dispatch", async ({
    page,
  }) => {
    test.setTimeout(120000);
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    page.on("pageerror", (err) => pageErrors.push(String(err)));

    const suffix = Date.now().toString().slice(-5);
    const applicantName = `Ananya Chatbot ${suffix}`;
    const applicantEmail = `ananya.p4.${suffix}@synth-crm.invalid`;
    const applicantPhone = `90000${suffix}`;

    // 1. Open published job on Career Page (Desktop 1440x900)
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/careers/acme-staffing-synth/jobs/senior-python-engineer-acme", {
      waitUntil: "networkidle",
    });

    await page.getByRole("button", { name: /Chat Assistant/i }).click();
    const chatbotRegion = page.getByRole("region", { name: "Recruitment Chatbot" });
    await expect(chatbotRegion).toBeVisible();

    // 2. Test EN -> TA -> HI -> EN language switcher live
    await chatbotRegion.getByRole("button", { name: "தமிழ்" }).click();
    await expect(chatbotRegion.getByText(/மொழி தமிழுக்கு மாற்றப்பட்டது/i)).toBeVisible();

    await chatbotRegion.getByRole("button", { name: "हिन्दी" }).click();
    await expect(chatbotRegion.getByText(/भाषा हिंदी में बदल दी गई है/i)).toBeVisible();

    await chatbotRegion.getByRole("button", { name: "English" }).click();
    await expect(chatbotRegion.getByText(/Language switched to English/i)).toBeVisible();

    // 3. Privacy check: unverified session asks for verification before returning status
    await chatbotRegion.getByRole("button", { name: "Check Status" }).click();
    await expect(
      chatbotRegion.getByText(/Candidate Portal with your password or passkey/i)
    ).toBeVisible();

    // 4. Start 9-field conversational intake + DPDP consent + PDF CV
    await chatbotRegion.getByRole("button", { name: "Apply / Intake" }).click();
    await chatbotRegion.getByLabel("Full Name").fill(applicantName);
    await chatbotRegion.getByLabel("Email").fill(applicantEmail);
    await chatbotRegion.getByLabel("Mobile (+91)").fill(applicantPhone);
    await chatbotRegion.getByLabel(/India DPDP Act 2023/i).check();
    await chatbotRegion.getByRole("button", { name: /Save Identity & Continue/i }).click();
    await expect(chatbotRegion.getByText(/highest education/i).last()).toBeVisible({
      timeout: 15000,
    });

    const msgInput = chatbotRegion.getByLabel("Chatbot message input");
    const sendBtn = chatbotRegion.getByRole("button", { name: "Send" });

    const steps: Array<[string, RegExp]> = [
      ["B.Tech Computer Science, Anna University", /work experience/i],
      ["4.5 years", /current or target job role/i],
      ["Senior Python Backend Engineer", /technical or functional skills/i],
      ["Python, Django, MySQL 8, Celery, React", /top project or achievement/i],
      ["Built multi-tenant recruitment CRM APIs and proctoring pipeline", /expected annual CTC/i],
      ["15 LPA", /notice period/i],
      ["30 days", /preferred availability/i],
      ["Weekdays 11 AM - 4 PM IST", /Final step: please upload your CV/i],
    ];
    for (const [ans, nextPrompt] of steps) {
      await msgInput.fill(ans);
      await sendBtn.click();
      await expect(chatbotRegion.getByText(nextPrompt).last()).toBeVisible({ timeout: 15000 });
    }

    await expect(chatbotRegion.getByRole("button", { name: /Upload CV/i })).toBeVisible({
      timeout: 15000,
    });
    const cvInput = chatbotRegion.locator('input[type="file"]');
    await cvInput.setInputFiles({
      name: `cv_chat_${suffix}.pdf`,
      mimeType: "application/pdf",
      buffer: makeRealPdfBuffer([
        applicantName,
        "Role: Senior Python Backend Engineer",
        "Experience: 4.5 years with Python, Django, MySQL, Celery",
        "Education: B.Tech Computer Science",
      ]),
    });

    await expect(chatbotRegion.getByText("AI Resume Match")).toBeVisible({ timeout: 15000 });
    await page.screenshot({ path: "test-results/phase4-chatbot-career-desktop.png" });

    // 5. Trigger Recruiter Handoff
    await chatbotRegion.getByRole("button", { name: "Talk to Recruiter" }).click();
    await expect(chatbotRegion.getByText(/escalated to a .* recruiter/i)).toBeVisible();

    // Check Career Page + open chatbot responsiveness on Phone (390x844)
    await page.setViewportSize({ width: 390, height: 844 });
    const phoneCareerOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth
    );
    expect(phoneCareerOverflow).toBe(false);
    await page.screenshot({ path: "test-results/phase4-chatbot-career-phone.png" });

    // 6. Recruiter reviews handoff in Staff Console (/app/chatbot), replies & sends WhatsApp
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Work Email").fill("recruiter@acme.example.test");
    await page.getByLabel("Password").fill("SynthDemo@2026!");
    await page.getByLabel(/Company Workspace Slug/i).fill("acme-staffing-synth");
    await page.getByRole("button", { name: "Sign In" }).click();

    await page.getByRole("link", { name: /Chatbot & Messaging/i }).click();
    await expect(page.getByRole("heading", { name: /Chatbot & WhatsApp Messaging/i })).toBeVisible();

    await page.getByRole("button", { name: "Handoffs Only" }).click();
    const candidateBtn = page.getByRole("button", { name: new RegExp(applicantName, "i") }).first();
    await expect(candidateBtn).toBeVisible({ timeout: 10000 });
    await candidateBtn.click();

    await expect(page.getByText("Pending Recruiter Handoff")).toBeVisible();
    await page.getByLabel("Recruiter Reply").fill("Hi, we reviewed your profile and scheduled follow-up.");
    await page.getByRole("button", { name: "Send Reply" }).click();
    await expect(page.getByText(/Recruiter response posted and logged/i)).toBeVisible();

    // Inbound-first rule: unsolicited WhatsApp before candidate messages first must be blocked (403)
    await page.getByLabel(/Recipient Indian Mobile/i).fill(applicantPhone);
    await page.getByLabel("Language", { exact: true }).selectOption("ta");
    await page.getByRole("button", { name: "Send WhatsApp Message" }).click();
    await expect(page.getByText(/inbound-first/i)).toBeVisible();
    const expected403Idx = consoleErrors.findIndex((msg) => msg.includes("403 (Forbidden)"));
    if (expected403Idx !== -1) consoleErrors.splice(expected403Idx, 1);

    // Candidate initiates an inbound WhatsApp message via signed Cloud API webhook
    const apiBase = process.env.PLAYWRIGHT_API_URL || "http://127.0.0.1:8000";
    const waSecret = process.env.WHATSAPP_APP_SECRET || "e2e-phase6-wa-secret";
    const waPayload = JSON.stringify({
      object: "whatsapp_business_account",
      entry: [
        {
          changes: [
            {
              value: {
                messages: [
                  {
                    id: `wamid.E2E.${suffix}`,
                    from: `91${applicantPhone}`,
                    type: "text",
                    text: { body: "vanakkam" },
                  },
                ],
              },
            },
          ],
        },
      ],
    });
    const waSig = "sha256=" + createHmac("sha256", waSecret).update(waPayload).digest("hex");
    const webhookRes = await page.request.post(
      `${apiBase}/api/v1/webhooks/whatsapp/acme-staffing-synth/`,
      {
        data: waPayload,
        headers: {
          "Content-Type": "application/json",
          "X-Hub-Signature-256": waSig,
        },
      }
    );
    expect(webhookRes.status()).toBe(200);

    // Dispatch Tamil WhatsApp reply now that candidate messaged first
    await page.getByRole("button", { name: "Send WhatsApp Message" }).click();
    await expect(page.getByText(/WhatsApp dispatched to/i)).toBeVisible();

    // Tablet responsiveness on Staff Chatbot Inbox
    await page.setViewportSize({ width: 768, height: 1024 });
    const tabletOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth
    );
    expect(tabletOverflow).toBe(false);
    await page.screenshot({ path: "test-results/phase4-inbox-tablet.png", fullPage: true });

    expect(pageErrors, `Page errors: ${pageErrors.join(" | ")}`).toHaveLength(0);
    expect(consoleErrors, `Console errors: ${consoleErrors.join(" | ")}`).toHaveLength(0);
  });
});
