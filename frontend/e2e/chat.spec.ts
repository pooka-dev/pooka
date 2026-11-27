import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

const doctor = {
  runtimes: [
    { id: "claude", label: "Claude Code", model: "claude-opus-5-5", available: true },
    { id: "codex", label: "Codex CLI", model: "gpt-6.2-astra", available: true },
  ],
  priorities: { chat: ["claude", "codex"], document: [], web: [] },
};

test.beforeEach(async ({ page }) => {
  const credentials = { email: `cli-${randomUUID()}@example.com`, password: randomUUID() + "Aa1!" };
  expect((await page.request.post("/api/auth/register", { data: credentials })).status()).toBe(201);
  expect((await page.request.post("/api/auth/login", { data: credentials })).ok()).toBeTruthy();
  await page.route("**/api/workbench/runtime/doctor", (r) => r.fulfill({ json: doctor }));
  // Every CLI endpoint is intercepted. Tests run without a provider account.
  await page.route("**/cli-chat", (r) => r.fulfill({ json: { messages: [] } }));
  await page.route("**/cli-preferences", (r) => r.fulfill({ json: r.request().postDataJSON() }));
  await page.goto("/chat");
  await page.getByRole("button", { name: "Reject optional" }).click();
});

test("the destination button and Enter each send a single CLI message", async ({ page }) => {
  const input = page.getByRole("textbox", { name: "CLI 입력" });
  const send = page.getByRole("button", { name: "Claude Code로 보내기" });
  const runtimeSettings = page.getByRole("button", { name: /실행기 설정 Claude Code · 보통/ });
  await runtimeSettings.click();
  const selected = page.getByRole("combobox", { name: "실행기", exact: true });
  await expect(selected).toHaveValue("claude");
  await expect(selected.locator("option")).toHaveCount(2);
  await expect(page.getByLabel("노력 수준")).toHaveValue("medium");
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
  await expect(page.getByRole("button", { name: "최근 대화 최대 1턴 포함" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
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
  await page.getByRole("button", { name: "방 작업" }).click();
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
    return route.fulfill({ contentType: "application/x-ndjson", body: '{"type":"start"}\n' });
  });
  const input = page.getByRole("textbox", { name: "CLI 입력" });
  await input.fill("잘린 연결의 합성 초안");
  await input.press("Enter");
  await expect(page.getByRole("alert").getByText("전송 또는 완료 여부를 확인하지 못했습니다")).toBeVisible();
  await page.getByRole("button", { name: "초안으로 돌아가기" }).click();
  await expect(input).toHaveValue("잘린 연결의 합성 초안");
  expect(posts).toBe(1);
});
