import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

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
  await page.getByRole("button", { name: "Reject optional" }).click();
  await page.getByRole("button", { name: "확인 필요", exact: true }).click();
  const attention = page.getByRole("dialog", { name: "확인 필요" });
  await attention.getByRole("button", { name: "포털 로그인 · 구매 포털" }).click();
  const workbench = page.getByRole("dialog", { name: "방 작업" });
  await expect(workbench.getByRole("heading", { name: rule.name })).toBeFocused();
  expect(resumed).toBe(0);
  await workbench.getByRole("button", { name: "로그인 완료 · 재개" }).click();
  await expect(workbench.getByRole("button", { name: "로그인 완료 · 재개" })).toHaveCount(0);
  expect(resumed).toBe(1);
});
