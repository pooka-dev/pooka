import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

test.beforeEach(async ({ page, baseURL }) => {
  await page.context().addCookies([{ name: "pooka_locale", value: "ko", url: baseURL! }]);
});
test("attention opens a different room and explicitly resumes only the selected login occurrence", async ({
  page,
}) => {
  const credentials = {
    email: `attention-${randomUUID()}@example.com`,
    password: randomUUID() + "Aa1!",
  };
  expect((await page.request.post("/api/auth/register", { data: credentials })).status()).toBe(201);
  expect((await page.request.post("/api/auth/login", { data: credentials })).ok()).toBeTruthy();
  const room = await (
    await page.request.post("/api/conversations", { data: { title: "구매 포털" } })
  ).json();
  const run = randomUUID();
  const rule = {
    id: randomUUID(),
    enabled: true,
    name: "납기 갱신",
    interval_minutes: 60,
    timezone: "UTC",
    url: "https://example.test/",
    last_status: "WAITING_AUTH",
    active_id: run,
    missed_count: 0,
  };
  let resumed = 0;
  await page.route("**/api/workbench/attention", (route) =>
    route.fulfill({
      json: resumed
        ? []
        : [
            {
              kind: "login",
              room_id: room.id,
              room_title: room.title,
              title: rule.name,
              occurred_at: "2026-11-28T00:00:00Z",
              run_id: run,
              rule_id: rule.id,
            },
          ],
    }),
  );
  await page.route("**/monitors", (route) =>
    route.fulfill({
      json: [{ ...rule, last_status: resumed ? "QUEUED" : "WAITING_AUTH" }],
    }),
  );
  await page.route("**/resume?expected_run=*", (route) => {
    const url = new URL(route.request().url());
    expect(url.pathname).toBe(`/api/workbench/conversations/${room.id}/monitors/${rule.id}/resume`);
    expect(url.searchParams.get("expected_run")).toBe(run);
    resumed++;
    return route.fulfill({ json: { ...rule, last_status: "QUEUED" } });
  });
  await page.goto("/chat");
  await page.getByRole("button", { name: "선택 쿠키 거부" }).click();
  await page.getByRole("button", { name: "확인 필요", exact: true }).click();
  const attention = page.getByRole("complementary", { name: "확인 필요" });
  await attention.getByRole("button", { name: /포털 로그인 · 납기 갱신/ }).click();
  const workbench = page.getByRole("region", { name: "예약 작업" });
  await expect(workbench.getByRole("heading", { name: rule.name })).toBeFocused();
  expect(resumed).toBe(0);
  await workbench.getByRole("button", { name: "로그인 완료 · 재개" }).click();
  await expect(workbench.getByRole("button", { name: "로그인 완료 · 재개" })).toHaveCount(0);
  expect(resumed).toBe(1);
});

test("an unavailable attention room preserves the current chat and unsubmitted draft", async ({ page }) => {
  const credentials = {
    email: `attention-${randomUUID()}@example.com`,
    password: randomUUID() + "Aa1!",
  };
  expect((await page.request.post("/api/auth/register", { data: credentials })).status()).toBe(201);
  expect((await page.request.post("/api/auth/login", { data: credentials })).ok()).toBeTruthy();
  const current = await (
    await page.request.post("/api/conversations", { data: { title: "초안 작성 중" } })
  ).json();
  const target = randomUUID();
  const targetRun = randomUUID();
  const targetRule = randomUUID();
  await page.route("**/api/workbench/runtime/doctor", (route) => route.fulfill({ json: {
    runtimes: [{ id: "claude", label: "Claude Code", model: "claude-opus-5-5", available: true }],
    priorities: { chat: ["claude"], document: [], web: [] },
  } }));
  await page.route("**/api/workbench/attention", (route) => route.fulfill({ json: [{
    kind: "login", room_id: target, room_title: "예약 방", run_id: targetRun, rule_id: targetRule,
    title: "합성 납기 예약", occurred_at: "2026-11-28T00:00:00Z",
  }] }));
  await page.route(`**/api/workbench/conversations/${target}/monitors`, (route) =>
    route.fulfill({ status: 404, json: { detail: "Synthetic missing room" } }));
  await page.goto(`/chat?id=${current.id}`);
  await page.getByRole("button", { name: "선택 쿠키 거부" }).click();
  await expect(page.locator("[data-chat-room-heading]")).toHaveText("초안 작성 중");
  await page.getByRole("textbox", { name: "CLI 입력" }).fill("작성한 합성 초안을 유지합니다.");
  await page.getByRole("button", { name: "확인 필요", exact: true }).click();
  const dialog = page.getByRole("complementary", { name: "확인 필요" });
  await dialog.getByRole("button", { name: /합성 납기 예약/ }).click();
  const schedule = page.getByRole("region", { name: "예약 작업" });
  await expect(schedule.getByRole("alert")).toContainText("Synthetic missing room");
  await schedule.getByRole("button", { name: "뒤로 가기" }).click();
  await expect(page).toHaveURL(new RegExp(current.id));
  await expect(page.getByRole("textbox", { name: "CLI 입력" })).toHaveValue("작성한 합성 초안을 유지합니다.");
});
