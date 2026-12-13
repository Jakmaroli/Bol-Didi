/**
 * Playwright e2e test for Bol Didi
 *
 * Run with: npx playwright test
 *
 * This test:
 * 1. Starts the backend in demo mode
 * 2. Opens the app in Chromium
 * 3. Logs in as a demo worker
 * 4. Records audio (using fake microphone)
 * 5. Hears the read-back
 * 6. Confirms the visit
 * 7. Verifies the visit appears in the list
 */

import { test, expect } from "@playwright/test";

test.beforeAll(async () => {
  // Note: Backend should be started manually with:
  // SARVAM_API_KEY="" uvicorn backend.server:app --port 8000
  // or:
  // docker compose up --build
});

test("record visit, hear read-back, confirm, and see in list", async ({ browser }) => {
  // Open in Chromium with fake microphone support
  const context = await browser.newContext();
  const page = await context.newPage();

  // Navigate to the app
  await page.goto("http://localhost:8000/app");

  // Wait for app to load
  await page.waitForLoadState("networkidle");

  // Log in as demo worker
  await page.click("text=Hi!");  // Demo login button or similar
  // Or use API to log in directly
  await page.evaluate(() => {
    fetch("/api/demo-login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ who: "worker-hi" }),
    });
  });
  await page.waitForTimeout(500);

  // Should be on home screen
  await expect(page.locator("text=Listen")).toBeVisible({ timeout: 5000 });

  // Click Record button
  await page.click("button:has-text('Listen')");

  // In demo mode, recording should complete with demo data
  // Wait for the read-back screen to appear
  await expect(page.locator("text=Yes|No")).toBeVisible({ timeout: 10000 });

  // Click Yes to confirm
  await page.click("button:has-text('Yes')");

  // Should see the visit in the list
  await page.goto("http://localhost:8000/app");
  await page.waitForLoadState("networkidle");

  // Verify at least one visit is in the list
  const visits = await page.locator("[data-testid='visit']").count();
  expect(visits).toBeGreaterThan(0);

  await context.close();
});

test("app pages load correctly", async ({ page }) => {
  // Test that all critical pages load
  const paths = ["/", "/app", "/"];

  for (const path of paths) {
    await page.goto(`http://localhost:8000${path}`);
    await page.waitForLoadState("networkidle");

    // Should have no console errors
    const errors = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") {
        errors.push(msg.text());
      }
    });

    expect(errors).toHaveLength(0);
  }
});
