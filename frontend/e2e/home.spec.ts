import { test, expect } from "@playwright/test";

test.describe("Home Page", () => {
  test("should load the home page", async ({ page }) => {
    await page.goto("/");
    await expect(page).toHaveTitle("pooka");
  });

  test("should have navigation elements", async ({ page }) => {
    await page.goto("/");

    // Check for main navigation elements
    const nav = page.getByRole("navigation");
    await expect(nav).toBeVisible();
  });

  test("should be accessible", async ({ page }) => {
    await page.goto("/");

    // Basic accessibility checks
    // Main landmark should exist
    await expect(page.getByRole("main")).toBeVisible();

    // Page should have a heading
    const heading = page.getByRole("heading", { level: 1 });
    await expect(heading).toBeVisible();
  });
});

test.describe("Navigation", () => {
  test("unauthenticated user should see login link", async ({ page }) => {
    // Clear any stored auth state
    await page.context().clearCookies();
    await page.goto("/");

    // Should have login/sign in link
    const loginLink = page.getByRole("link", { name: /log in|sign in/i });
    await expect(loginLink).toBeVisible();
  });

  test("opens the public demo from the product home", async ({ page }) => {
    await page.goto("/");
    await page.locator("main a[href='/prototype']").click();
    await expect(page).toHaveURL(/\/prototype$/);
  });

  test("shows service examples from the current catalog and switches page language", async ({
    page,
  }) => {
    await page.goto("/?lang=ko");
    await expect(page.locator("#top")).toHaveAttribute("lang", "ko");
    const tabs = page.getByRole("tab");
    const count = await tabs.count();
    if (count > 0) {
      await page.locator("nav a[href='#services']").click();
      await tabs.first().focus();
      await page.keyboard.press("End");
      await expect(tabs.last()).toHaveAttribute("aria-selected", "true");
      await expect(page.getByRole("tabpanel")).toBeVisible();
    } else {
      await expect(page.locator("nav a[href='#services']")).toHaveCount(0);
    }
    await page.getByRole("link", { name: /English/ }).click();
    await expect(page.locator("#top")).toHaveAttribute("lang", "en");
  });
});

test.describe("Responsive Design", () => {
  test("should work on mobile viewport", async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 667 });
    await page.goto("/");

    // Page should still be functional
    await expect(page.getByRole("main")).toBeVisible();
  });

  test("should work on tablet viewport", async ({ page }) => {
    await page.setViewportSize({ width: 768, height: 1024 });
    await page.goto("/");

    // Page should still be functional
    await expect(page.getByRole("main")).toBeVisible();
  });
});
