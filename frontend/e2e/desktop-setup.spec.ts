import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

test("a desktop profile sets up its agent and browser before finishing the guide", async ({ page, baseURL }) => {
  const account = { email: `setup-${randomUUID()}@example.com`, password: randomUUID() + "Aa1!" };
  expect((await page.request.post("/api/auth/register", { data: account })).status()).toBe(201);
  expect((await page.request.post("/api/auth/login", { data: account })).ok()).toBeTruthy();
  await page.context().addCookies([{ name: "pooka_locale", value: "ko", url: baseURL! }]);
  await page.addInitScript(() => Object.defineProperty(window, "agentKitDesktop", { value: {} }));
  let installed = false;
  await page.route("**/api/workbench/runtime/doctor", route => route.fulfill({ json: {
    priorities: { chat: [], document: [], web: [] },
    runtimes: [
      { id: "claude", label: "Claude Code", installed: false, available: false, install_url: "https://code.claude.com/docs/en/setup" },
      { id: "codex", label: "Codex CLI", installed: true, available: false, auth: "not_configured" },
      { id: "chrome", label: "Google Chrome", installed: true, available: true },
      { id: "ego-lite", label: "ego lite", installed, available: installed, install_url: "https://lite.ego.app/" },
    ],
  } }));
  await page.goto("/chat");
  const guide = page.getByRole("region", { name: "시작 가이드" });
  await expect(guide.getByRole("heading", { name: /1\/2/ })).toBeVisible();
  await expect(guide.getByText(/codex login/)).toBeVisible();
  await expect(guide.getByRole("link", { name: "Claude Code 공식 안내" })).toBeVisible();
  await guide.getByRole("button", { name: "브라우저 설정으로" }).click();
  await expect(guide.getByRole("heading", { name: /2\/2/ })).toBeFocused();
  await expect(guide.getByRole("link", { name: "ego lite 공식 안내" })).toHaveAttribute("href", "https://lite.ego.app/");
  installed = true;
  await guide.getByRole("button", { name: "다시 점검" }).click();
  await expect(guide.getByText("감지됨", { exact: true })).toBeVisible();
  await guide.getByRole("combobox", { name: /웹 예약 브라우저/ }).selectOption("chrome");
  await page.route("**/api/workbench/runtime/chrome-profile", route => route.fulfill({ json: { status: "CHROME_OPEN" } }));
  const opened = page.waitForRequest(request => request.method() === "POST" && request.url().endsWith("/runtime/chrome-profile"));
  await guide.getByRole("button", { name: "Chrome 업무 프로필 열기" }).click();
  await opened;
  await guide.getByRole("button", { name: "가이드 마치기" }).click();
  await expect(guide).toHaveCount(0);
  const profile = await (await page.request.get("/api/users/me")).json();
  expect(profile.onboarding_completed_at).toBeTruthy();
  expect(profile.monitor_browser).toBe("chrome");
  await page.reload();
  await expect(page.getByRole("region", { name: "에이전트 대화" })).toBeVisible();
  await expect(guide).toHaveCount(0);
  await page.goto("/settings/runtime");
  await page.getByRole("button", { name: "시작 가이드 열기" }).click();
  await expect(guide.getByRole("heading", { name: /1\/2/ })).toBeVisible();
});
