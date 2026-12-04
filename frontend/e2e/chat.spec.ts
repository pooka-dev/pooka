import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

const doctor = {
  runtimes: [
    { id: "claude", label: "Claude Code", model: "claude-opus-5-5", available: true },
    { id: "codex", label: "Codex CLI", model: "gpt-6.2-astra", available: true },
  ],
  priorities: { chat: ["claude", "codex"], document: [], web: [] },
};

test.beforeEach(async ({ page, baseURL }) => {
  await page.context().addCookies([{ name: "pooka_locale", value: "ko", url: baseURL! }]);
  const credentials = { email: `cli-${randomUUID()}@example.com`, password: randomUUID() + "Aa1!" };
  expect((await page.request.post("/api/auth/register", { data: credentials })).status()).toBe(201);
  expect((await page.request.post("/api/auth/login", { data: credentials })).ok()).toBeTruthy();
  await page.route("**/api/workbench/runtime/doctor", (r) => r.fulfill({ json: doctor }));
  // Every CLI endpoint is intercepted. Tests run without a provider account.
  await page.route("**/cli-chat", (r) => r.fulfill({ json: { messages: [] } }));
  await page.route("**/cli-preferences", (r) => r.fulfill({ json: r.request().postDataJSON() }));
  await page.goto("/chat");
  await page.getByRole("button", { name: "선택 쿠키 거부" }).click();
});

test("the destination button and Enter each send a single CLI message", async ({ page }) => {
  const input = page.getByRole("textbox", { name: "CLI 입력" });
  const send = page.getByRole("button", { name: "Claude Code로 보내기" });
  const runtimeSettings = page.getByRole("button", { name: /실행기 설정 Claude Code · Default \(claude-opus-5-5\) · 보통/ });
  await runtimeSettings.click();
  const selected = page.getByRole("combobox", { name: "실행기", exact: true });
  await expect(selected).toHaveValue("claude");
  await expect(selected.locator("option")).toHaveCount(2);
  await expect(page.getByRole("group", { name: "노력 수준" }).getByRole("button", { name: "보통", pressed: true })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(runtimeSettings).toBeFocused();
  await expect(send).toBeDisabled();

  let release!: () => void;
  const firstAnswer = new Promise<void>((resolve) => {
    release = resolve;
  });
  let count = 0;
  await page.route("**/cli-chat", async (r) => {
    if (r.request().method() === "GET") return r.fulfill({ json: { messages: [] } });
    count++;
    expect(r.request().postDataJSON()).toMatchObject({
      allow_external: true,
      include_recent: count > 1,
      ...(count > 1 ? { recent_limit: 1 } : {}),
      engine: "claude",
    });
    if (count === 1) await firstAnswer;
    const text = `실행 결과 ${count}`;
    return r.fulfill({
      contentType: "application/x-ndjson",
      body: [{ type: "start" }, { type: "text", text }, { type: "done" }]
        .map((o) => JSON.stringify(o))
        .join("\n"),
    });
  });
  await input.fill("첫 줄");
  await input.press("Shift+Enter");
  await input.pressSequentially("second line");
  await expect(input).toHaveValue("첫 줄\nsecond line");
  expect(count).toBe(0);
  await input.dispatchEvent("keydown", { key: "Enter", isComposing: true });
  await expect(input).toHaveValue("첫 줄\nsecond line");
  expect(count).toBe(0);
  await input.press("Enter");
  await expect(page.getByRole("button", { name: "실행 중지" })).toBeVisible();
  await expect(input).toHaveValue("");
  release();
  await expect(page.getByText("실행 결과 1", { exact: true })).toBeVisible();
  await input.fill("두 번째 질문");
  await send.click();
  await expect(page.getByText("실행 결과 2", { exact: true })).toBeVisible();
  await expect(page.getByText("실행 결과 1", { exact: true })).toBeVisible();
  expect(count).toBe(2);
});

test("an unavailable installation can still open local room tools", async ({ page }) => {
  await page.route("**/api/workbench/runtime/doctor", (r) =>
    r.fulfill({
      json: {
        ...doctor,
        runtimes: doctor.runtimes.map((item) => ({
          ...item,
          available: false,
          detail: "로그인 필요",
        })),
      },
    }),
  );
  await page.reload();
  await expect(page.getByRole("button", { name: /실행기 설정 실행기 선택/ })).toBeDisabled();
  await expect(page.getByRole("button", { name: "CLI에 보내기" })).toBeDisabled();
  await page.getByRole("button", { name: "문서 작업 열기" }).click();
  await expect(page.getByRole("button", { name: "작업용 채팅방 만들기" })).toBeVisible();
});

test("a rejected CLI request shows its error without retrying another provider", async ({
  page,
}) => {
  const attempts: string[] = [];
  await page.route("**/cli-chat", (r) => {
    attempts.push(r.request().postDataJSON().engine);
    return r.fulfill({ status: 503, json: { detail: "CLI 계정 로그인이 필요합니다." } });
  });
  await page.getByRole("textbox", { name: "CLI 입력" }).fill("합성 입력");
  await page.getByRole("button", { name: "Claude Code로 보내기" }).click();
  await expect(
    page.getByRole("alert").filter({ hasText: "CLI 계정 로그인이 필요합니다." }),
  ).toBeVisible();
  await page.getByRole("button", { name: "초안으로 돌아가기" }).click();
  await expect(page.getByRole("textbox", { name: "CLI 입력" })).toBeFocused();
  await expect(page.getByRole("textbox", { name: "CLI 입력" })).toHaveValue("합성 입력");
  expect(attempts).toEqual(["claude"]);
});

test("a disconnected response preserves a draft with an unconfirmed delivery notice", async ({ page }) => {
  let posts = 0;
  await page.route("**/cli-chat", (route) => {
    if (route.request().method() === "GET") return route.fulfill({ json: { messages: [] } });
    posts++;
    return route.fulfill({ contentType: "application/x-ndjson", body: [
      { type: "start" }, { type: "text", text: "완료 여부가 불명확한 응답" }, { type: "saving" },
    ].map((event) => JSON.stringify(event)).join("\n") + "\n" });
  });
  const input = page.getByRole("textbox", { name: "CLI 입력" });
  await input.fill("잘린 연결의 합성 초안");
  await input.press("Enter");
  await expect(page.getByRole("alert").getByText("전송 또는 완료 여부를 확인하지 못했습니다")).toBeVisible();
  await expect(page.getByRole("group", { name: "전송 또는 완료 확인 불가" })).toContainText("마지막 확인");
  await page.getByRole("button", { name: "초안으로 돌아가기" }).click();
  await expect(input).toHaveValue("잘린 연결의 합성 초안");
  expect(posts).toBe(1);
});

test("Codex throttling preserves its draft and does not switch engines", async ({ page }) => {
  const attempts: string[] = [];
  await page.route("**/cli-chat", (route) => {
    if (route.request().method() === "GET") return route.fulfill({ json: { messages: [] } });
    attempts.push(route.request().postDataJSON().engine);
    return route.fulfill({ status: 429, json: { detail: "Synthetic request limit" } });
  });
  await page.getByRole("button", { name: /실행기 설정 Claude Code/ }).click();
  await page.getByRole("combobox", { name: "실행기", exact: true }).selectOption("codex");
  await page.keyboard.press("Escape");
  const input = page.getByRole("textbox", { name: "CLI 입력" });
  await input.fill("Codex 합성 초안");
  await input.press("Enter");
  await expect(page.getByRole("alert").getByText(/요청이 제한됐습니다/)).toBeVisible();
  await page.getByRole("button", { name: "초안으로 돌아가기" }).click();
  await expect(input).toHaveValue("Codex 합성 초안");
  expect(attempts).toEqual(["codex"]);
});

test("narrow navigation asks before leaving an active CLI, and staying keeps it running", async ({ page }) => {
  await page.setViewportSize({ width: 720, height: 600 });
  let unblock!: () => void;
  const pending = new Promise<void>((resolve) => { unblock = resolve; });
  await page.route("**/cli-chat", async (route) => {
    if (route.request().method() === "GET") return route.fulfill({ json: { messages: [] } });
    await pending;
    return route.fulfill({ contentType: "application/x-ndjson",
      body: '{"type":"start"}\n{"type":"text","text":"합성 실행 유지"}\n{"type":"done"}\n' });
  });
  const input = page.getByRole("textbox", { name: "CLI 입력" });
  await input.fill("진행 중인 합성 요청");
  const started = page.waitForRequest((request) => request.url().endsWith("/cli-chat") && request.method() === "POST");
  await input.press("Enter");
  await started;
  await expect(page.getByText("Claude Code · 요청을 보내는 중", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "실행 중지" })).toBeVisible();
  try {
    await page.getByRole("button", { name: "채팅방 목록 열기" }).click();
    await page.getByRole("button", { name: "계정" }).click();
    await page.getByRole("menuitem", { name: "프로필" }).click();
    const guard = page.getByRole("dialog", { name: "실행을 중단하고 이동" });
    await expect(guard.getByRole("button", { name: "이 방에 머물기" })).toBeFocused();
    await expect(page.getByRole("dialog")).toHaveCount(1);
    await guard.getByRole("button", { name: "이 방에 머물기" }).click();
    await expect(page).toHaveURL(/\/chat(?:\?|$)/);
    await page.getByRole("button", { name: "대화 사이드바 닫기" }).click();
    await expect(page.getByRole("button", { name: "실행 중지" })).toBeVisible();
  } finally {
    unblock();
  }
  await expect(page.getByText("합성 실행 유지", { exact: true })).toBeVisible();
});

test("the language preference updates chat and settings without remounting the room", async ({
  page,
}) => {
  const roomResponse = await page.request.post("/api/conversations", {
    data: { title: "합성 납기 검토" },
  });
  expect(roomResponse.ok()).toBeTruthy();
  const room = await roomResponse.json();
  await page.goto("/chat?id=" + room.id);
  await expect(page.locator("[data-chat-room-heading]")).toHaveText(room.title);
  const roomUrl = page.url();
  const draft = "검토기한 2026-12-01";
  await page.getByRole("textbox", { name: "CLI 입력" }).fill(draft);
  await page.getByRole("button", { name: "채팅 더 보기", exact: true }).click();
  await page.getByRole("menuitem", { name: "화면 표시 설정", exact: true }).click();
  await page.getByRole("combobox", { name: "언어", exact: true }).selectOption("en");
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(page.getByRole("complementary", { name: "Appearance settings" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "More chat actions", exact: true })).toBeFocused();
  await expect(page.getByRole("textbox", { name: "CLI input" })).toHaveValue(draft);
  await expect(page.locator("[data-chat-room-heading]")).toHaveText(room.title);
  await expect(page).toHaveURL(roomUrl);

  let release!: () => void;
  const waiting = new Promise<void>((resolve) => { release = resolve; });
  let sends = 0;
  let cancels = 0;
  await page.route("**/cli-chat", async (route) => {
    if (route.request().method() === "GET") return route.fulfill({ json: { messages: [] } });
    sends++;
    await waiting;
    return route.fulfill({
      contentType: "application/x-ndjson",
      body: '{"type":"start"}\n{"type":"text","text":"한국어 CLI 원문"}\n{"type":"done"}\n',
    });
  });
  await page.route("**/cancel?*", (route) => {
    cancels++;
    return route.fulfill({ json: { cancelled: true } });
  });
  try {
    await page.getByRole("button", { name: "Send to Claude Code", exact: true }).click();
    await expect(page.getByRole("button", { name: "Stop run", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "More chat actions", exact: true }).click();
    await page.getByRole("menuitem", { name: "Appearance settings", exact: true }).click();
    await page.getByRole("combobox", { name: "Language", exact: true }).selectOption("ko");
    await expect(page.locator("html")).toHaveAttribute("lang", "ko");
    await page.keyboard.press("Escape");
    await expect(page.getByRole("button", { name: "실행 중지", exact: true })).toBeVisible();
  } finally {
    release();
  }
  await expect(page.getByText("한국어 CLI 원문", { exact: true })).toBeVisible();
  expect(sends).toBe(1);
  expect(cancels).toBe(0);
  await expect(page).toHaveURL(roomUrl);

  await page.goto("/settings/appearance");
  await expect(page.locator("html")).toHaveAttribute("lang", "ko");
  await expect(page.getByRole("heading", { name: "설정", exact: true })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "언어", exact: true })).toHaveValue("ko");
  await page.getByRole("combobox", { name: "언어", exact: true }).selectOption("en");
  await expect(page.getByRole("heading", { name: "Settings", exact: true })).toBeVisible();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(page.getByRole("combobox", { name: "Language", exact: true })).toHaveValue("en");
});
