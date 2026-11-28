import { expect, test } from "@playwright/test";

const VIEWPORTS = [
  { name: "desktop", width: 1440, height: 900 },
  { name: "tablet", width: 768, height: 1024 },
  { name: "phone", width: 390, height: 844 },
];

test.describe("Phase 0 System Readiness & OpenAPI Smoke", () => {
  for (const vp of VIEWPORTS) {
    test(`renders blue-and-white shell with live backend diagnostics on ${vp.name}`, async ({
      page,
    }) => {
      const consoleErrors: string[] = [];
      const pageErrors: string[] = [];
      page.on("console", (msg) => {
        if (msg.type() === "error") consoleErrors.push(msg.text());
      });
      page.on("pageerror", (err) => pageErrors.push(String(err)));

      test.setTimeout(60000);
      await page.setViewportSize({ width: vp.width, height: vp.height });
      await page.goto("/system-readiness", { waitUntil: "domcontentloaded" });

      await expect(
        page.getByRole("heading", { name: /System Readiness & Integration Diagnostics/i })
      ).toBeVisible({ timeout: 20000 });
      if (vp.name === "phone") {
        await expect(page.getByText("azure_openai").first()).toBeVisible({ timeout: 15000 });
        await expect(page.getByRole("table")).toBeHidden();
      } else {
        await expect(page.getByRole("cell", { name: "azure_openai" })).toBeVisible({
          timeout: 15000,
        });
      }
      await expect(page.getByText("Staff CRM Workspace")).toBeVisible();

      // Verify mandatory blue-and-white light theme tokens in computed CSS
      const themeTokens = await page.evaluate(() => {
        const rootStyle = getComputedStyle(document.documentElement);
        const bodyStyle = getComputedStyle(document.body);
        return {
          primary: rootStyle.getPropertyValue("--color-primary").trim().toLowerCase(),
          background: rootStyle.getPropertyValue("--color-background").trim().toLowerCase(),
          surface: rootStyle.getPropertyValue("--color-surface").trim().toLowerCase(),
          bodyBg: bodyStyle.backgroundColor,
          overflowX:
            document.documentElement.scrollWidth > document.documentElement.clientWidth,
        };
      });

      expect(themeTokens.primary).toBe("#2563eb");
      expect(themeTokens.background).toBe("#f8fafc");
      expect(themeTokens.surface).toBe("#ffffff");
      expect(themeTokens.overflowX).toBe(false);

      await page.screenshot({
        path: `test-results/phase0-${vp.name}.png`,
        fullPage: true,
      });

      expect(consoleErrors).toEqual([]);
      expect(pageErrors).toEqual([]);
    });
  }

  test("Swagger UI and OpenAPI schema load cleanly from backend", async ({ request }) => {
    const apiBase = process.env.PLAYWRIGHT_API_URL || "http://127.0.0.1:8000";
    const healthRes = await request.get(`${apiBase}/api/v1/health/`);
    expect(healthRes.status()).toBe(200);
    const healthJson = await healthRes.json();
    expect(healthJson.status).toBe("ok");

    const docsRes = await request.get(`${apiBase}/api/docs/`);
    expect(docsRes.status()).toBe(200);
    const docsHtml = await docsRes.text();
    expect(docsHtml.toLowerCase()).toContain("swagger");
  });
});
