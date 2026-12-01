import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

test("a desktop profile sets up its agent and browser before finishing the guide", async ({ page, baseURL }) => {
  const account = { email: `setup-${randomUUID()}@example.com`, password: randomUUID() + "Aa1!" };
  expect((await page.request.post("/api/auth/register", { data: account })).status()).toBe(201);
  expect((await page.request.post("/api/auth/login", { data: account })).ok()).toBeTruthy();
  await page.context().addCookies([{ name: "pooka_locale", value: "ko", url: baseURL! }]);
  await page.addInitScript(() => Object.defineProperty(window, "agentKitDesktop", { value: {} }));
  let installed = false;
  let connected = false;
  await page.route("**/api/workbench/runtime/doctor", route => route.fulfill({ json: {
    priorities: { chat: [], document: [], web: [] },
    runtimes: [
      { id: "claude", label: "Claude Code", installed: false, available: false, install_url: "https://code.claude.com/docs/en/setup" },
      { id: "codex", label: "Codex CLI", installed: true, available: connected, auth: connected ? "configured" : "not_configured", protocol: "ready" },
      { id: "chrome", label: "Google Chrome", installed: true, available: true },
      { id: "ego-lite", label: "ego lite", installed, available: installed, install_url: "https://lite.ego.app/" },
    ],
  } }));
  await page.goto("/chat");
  const guide = page.getByRole("region", { name: "시작 가이드" });
  await expect(guide.getByRole("heading", { name: /1\/2/ })).toBeVisible();
  await expect(guide.getByText("Codex CLI 계정 연결이 필요합니다.")).toBeVisible();
  await expect(guide.getByRole("link", { name: "설치 안내" })).toHaveAttribute("href", "https://code.claude.com/docs/en/setup");
  let login: { engine: string; state: string; url: string | null; detail: null } = { engine: "codex", state: "idle", url: null, detail: null };
  await page.route("**/api/workbench/runtime/cli-accounts/codex/login", route => {
    if (route.request().method() === "POST") login = { ...login, state: "waiting", url: "https://auth.openai.com/oauth/authorize?client_id=demo" };
    return route.fulfill({ json: login });
  });
  await guide.getByRole("button", { name: "Codex CLI 연결" }).click();
  await expect(guide.getByText("브라우저에서 Codex CLI 로그인을 마치면 자동으로 연결됩니다.")).toBeVisible();
  await expect(guide.getByRole("link", { name: "로그인 페이지 열기" })).toHaveAttribute("href", /^https:\/\/auth\.openai\.com\//);
  await expect(guide.getByRole("button", { name: "연결 취소" })).toBeFocused();
  connected = true;
  login = { ...login, state: "connected", url: null };
  await expect(guide.getByText("계정 연결됨")).toBeVisible({ timeout: 10_000 });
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
