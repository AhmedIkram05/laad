// @ts-check
const { test, expect } = require("@playwright/test");
const { ADMIN_USERNAME, ADMIN_PASSWORD } = require("./helpers.cjs");

test.describe("Authentication", () => {
  test("successful login redirects to dashboard", async ({ page }) => {
    await page.goto("/login");

    // Fill in login form
    await page.fill("#username", ADMIN_USERNAME);
    await page.fill("#password", ADMIN_PASSWORD);

    // Click sign in button
    await page.click("button[type=submit]");

    // Should redirect to dashboard (SPA pushState navigation)
    await page.waitForFunction(
      () => window.location.pathname.startsWith("/dashboard"),
      { timeout: 30_000 }
    );
    await expect(page.locator("h1")).toContainText("Anomalies", { timeout: 10_000 });
  });

  test("invalid credentials shows error message", async ({ page }) => {
    await page.goto("/login");

    // Fill in login form with bad password
    await page.fill("#username", ADMIN_USERNAME);
    await page.fill("#password", "wrongpassword");

    // Click sign in
    await page.click("button[type=submit]");

    // Should show error toast
    await expect(page.locator("text=Invalid username or password.")).toBeVisible({ timeout: 10_000 });
  });
});
