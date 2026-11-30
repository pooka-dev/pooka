import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";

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
      const email = `auth-${randomUUID()}@example.com`;
      const password = "wrongpassword";
      expect(
        (
          await page.request.post("/api/auth/register", {
            data: { email, password: `${randomUUID()}Aa1!` },
          })
        ).status(),
      ).toBe(201);

      const unknownAccount = await page.request.post("/api/auth/login", {
        data: { email: `unknown-${randomUUID()}@example.com`, password },
      });
      expect(unknownAccount.status()).toBe(401);
      expect(await unknownAccount.json()).toEqual({ detail: "Invalid email or password" });

      await page.goto("/login");

      await page.getByLabel("Email", { exact: true }).fill(email);
      await page.getByLabel("Password", { exact: true }).fill(password);
      const loginResponse = page.waitForResponse(
        (response) =>
          response.url().endsWith("/api/auth/login") && response.request().method() === "POST",
      );
      await page.getByRole("button", { name: "Login", exact: true }).click();
      const wrongPassword = await loginResponse;
      expect(wrongPassword.status()).toBe(unknownAccount.status());
      expect(await wrongPassword.json()).toEqual(await unknownAccount.json());
      await expect(
        page.locator("form").getByText("Invalid email or password", { exact: true }),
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
    async function registerAndSignIn(page: Page) {
      const credentials = {
        email: `auth-${randomUUID()}@example.com`,
        password: `${randomUUID()}Aa1!`,
      };
      expect((await page.request.post("/api/auth/register", { data: credentials })).status()).toBe(
        201,
      );
      await page.goto("/login");
      await page.getByLabel("Email", { exact: true }).fill(credentials.email);
      await page.getByLabel("Password", { exact: true }).fill(credentials.password);
      const loginResponse = page.waitForResponse(
        (response) =>
          response.url().endsWith("/api/auth/login") && response.request().method() === "POST",
      );
      await page.getByRole("button", { name: "Login", exact: true }).click();
      const response = await loginResponse;
      expect(response.ok()).toBeTruthy();
      const { user }: { user: { role: string } } = await response.json();
      return user.role;
    }

    test("opens the workspace for the signed-in user's role", async ({ page }) => {
      const role = await registerAndSignIn(page);
      await expect(page).toHaveURL(role === "admin" ? /\/dashboard$/ : /\/chat$/);
      await expect(page.getByRole("button", { name: "Account", exact: true })).toBeVisible();
    });

    test("shows the profile in the account menu", async ({ page }) => {
      await registerAndSignIn(page);
      await page.getByRole("button", { name: "Account", exact: true }).click();
      await expect(page.getByRole("menuitem", { name: "Profile", exact: true })).toBeVisible();
    });

    test("returns to login and clears workspace access on logout", async ({ page }) => {
      await registerAndSignIn(page);
      await page.getByRole("button", { name: "Account", exact: true }).click();
      await page.getByRole("menuitem", { name: "Log out", exact: true }).click();
      await expect(page).toHaveURL(/\/login$/);
      await page.goto("/chat");
      await expect(page).toHaveURL(/\/login(?:\?.*)?$/);
    });
  });
});
