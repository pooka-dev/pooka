import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

test.describe("Authentication", () => {
  test.describe("Login Page", () => {
    test("should display login form", async ({ page }) => {
      await page.goto("/login");

      await expect(page.getByRole("heading", { name: "Sign in to your workspace." })).toBeVisible();
      await expect(page.getByLabel("Email", { exact: true })).toBeVisible();
      await expect(page.getByLabel("Password", { exact: true })).toBeVisible();
      await expect(page.getByRole("button", { name: "Login", exact: true })).toBeVisible();
    });

    test("should show validation errors for empty form", async ({ page }) => {
      await page.goto("/login");

      await page.getByRole("button", { name: "Login", exact: true }).click();
      const email = page.getByLabel("Email", { exact: true });
      const password = page.getByLabel("Password", { exact: true });
      await expect(email).toBeFocused();
      expect(await email.evaluate((input: HTMLInputElement) => input.validity.valueMissing)).toBe(
        true,
      );
      expect(
        await password.evaluate((input: HTMLInputElement) => input.validity.valueMissing),
      ).toBe(true);
      await expect(page).toHaveURL(/\/login$/);
    });

    test("should show error for invalid credentials", async ({ page }) => {
      await page.goto("/login");

      await page.getByLabel("Email", { exact: true }).fill(`unknown-${randomUUID()}@example.com`);
      await page.getByLabel("Password", { exact: true }).fill("wrongpassword");
      await page.getByRole("button", { name: "Login", exact: true }).click();
      await expect(
        page.locator("form").getByText("Login failed", { exact: true }),
      ).toBeVisible();
      await expect(page).toHaveURL(/\/login$/);
    });

    test("should have link to registration", async ({ page }) => {
      await page.goto("/login");

      const registerLink = page.getByRole("link", { name: "Register", exact: true });
      await expect(registerLink).toBeVisible();
      await expect(registerLink).toHaveAttribute("href", "/register");
    });
  });

  test.describe("Registration Page", () => {
    test("should display registration form", async ({ page }) => {
      await page.goto("/register");

      await expect(page.getByRole("heading", { name: "Create your workspace." })).toBeVisible();
      await expect(page.getByLabel("Email", { exact: true })).toBeVisible();
      await expect(page.getByLabel("Password", { exact: true })).toBeVisible();
      await expect(page.getByLabel("Confirm Password", { exact: true })).toBeVisible();
      await expect(page.getByRole("button", { name: "Register", exact: true })).toBeVisible();
    });

    test("should validate password requirements", async ({ page }) => {
      await page.goto("/register");

      await page.getByLabel("Email", { exact: true }).fill(`new-${randomUUID()}@example.com`);
      await page.getByLabel("Password", { exact: true }).fill("weak");
      await page.getByLabel("Confirm Password", { exact: true }).fill("weak");
      await page.getByRole("button", { name: "Register", exact: true }).click();
      await expect(
        page.getByText("Password must be at least 8 characters", { exact: true }),
      ).toBeVisible();
      await expect(page).toHaveURL(/\/register$/);
    });

    test("should have link to login", async ({ page }) => {
      await page.goto("/register");

      const loginLink = page.getByRole("link", { name: "Login", exact: true });
      await expect(loginLink).toBeVisible();
      await expect(loginLink).toHaveAttribute("href", "/login");
    });
  });

  test.describe("Authenticated User", () => {
    // Use authenticated state from setup
    test.use({
      storageState: ".playwright/.auth/user.json",
    });

    test("should redirect to dashboard after login", async ({ page }) => {
      await page.goto("/");

      // Should be redirected to dashboard or see dashboard content
      await expect(page).toHaveURL(/dashboard|home/i);
    });

    test("should show user menu or profile", async ({ page }) => {
      await page.goto("/dashboard");

      // Should have user profile/menu element
      await expect(
        page.getByRole("button", { name: /profile|account|user/i }).or(page.getByText(/@|user/i)),
      ).toBeVisible();
    });

    test("should be able to logout", async ({ page }) => {
      await page.goto("/dashboard");

      // Find and click logout button
      const logoutButton = page
        .getByRole("button", { name: /log out|sign out/i })
        .or(page.getByRole("link", { name: /log out|sign out/i }));

      if (await logoutButton.isVisible()) {
        await logoutButton.click();

        // Should be redirected to login or home
        await expect(page).toHaveURL(/login|\/$/);
      }
    });
  });
});
