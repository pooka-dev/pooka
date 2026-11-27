import { randomUUID } from "node:crypto";
import { expect, test, type Locator, type Page } from "@playwright/test";

const doctor = {
  runtimes: [
    {
      id: "claude",
      label: "Claude Code",
      model: "claude-opus-5-5",
      location: "external",
      available: true,
    },
  ],
  priorities: { chat: ["claude"], document: [], web: [] },
};

async function openChat(page: Page, theme: "light" | "dark") {
  const credentials = {
    email: `design-${randomUUID()}@example.com`,
    password: randomUUID() + "Aa1!",
  };
  expect((await page.request.post("/api/auth/register", { data: credentials })).status()).toBe(201);
  expect((await page.request.post("/api/auth/login", { data: credentials })).ok()).toBeTruthy();
  await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
  await page.route("**/api/workbench/runtime/doctor", (route) => route.fulfill({ json: doctor }));
  await page.goto("/chat");
  await page.getByRole("button", { name: "Reject optional" }).click();
  await expect(page.locator("html")).toHaveClass(new RegExp(`\\b${theme}\\b`));
}

async function expectNoHorizontalOverflow(target: Locator) {
  await expect
    .poll(() => target.evaluate((element) => element.scrollWidth - element.clientWidth))
    .toBeLessThanOrEqual(1);
}

test("appearance settings keep the chat open and restore each group independently", async ({
  page,
}, testInfo) => {
  await page.setViewportSize({ width: 1320, height: 860 });
  await openChat(page, "light");
  const title = "거래처 납기와 발주 수량을 확인하는 방";
  for (const room of [title, "주간 현황표 검토", "월말 거래명세서", "구매팀 예약 확인"]) {
    expect(
      (await page.request.post("/api/conversations", { data: { title: room } })).ok(),
    ).toBeTruthy();
  }
  await page.reload();
  const sidebar = page.locator("aside[data-room-width]");
  const row = sidebar.getByRole("button", { name: title, exact: true });
  const roomHeading = page.locator("[data-chat-room-heading]");
  await row.click();
  await expect(roomHeading).toHaveText(title);
  const draft = page.getByRole("textbox", { name: "CLI 입력" });
  await draft.fill("확인할 납기를 작성 중입니다.");
  const button = page.getByRole("button", { name: "Appearance settings" });
  const panel = page.getByRole("dialog", { name: "Appearance settings" });
  const reading = page.locator('[data-reading-column="composer"]');
  const messages = page.locator('[data-reading-column="messages"]');
  const header = page.getByRole("region", { name: "에이전트 대화" }).locator("header").first();
  const group = (label: string) => panel.getByRole("group", { name: label });
  const choose = async (label: string, option: string) => {
    const radio = group(label).getByRole("radio", { name: option, exact: true });
    await radio.focus();
    await page.keyboard.press("Space");
    await expect(radio).toBeChecked();
  };
  await expect(sidebar).toHaveCSS("width", "240px");
  await expect(sidebar.getByRole("button", { name: "Workspace layout" })).toHaveCount(0);
  await expect(row).toHaveCSS("height", "32px");
  await expect(reading).toHaveCSS("width", "960px");
  await button.focus();
  await page.keyboard.press("Enter");
  await choose("List width", "Wide");
  await choose("Row spacing", "Compact");
  await choose("Reading width", "Focused");
  await page.screenshot({ path: testInfo.outputPath("workspace-layout.png") });
  await page.keyboard.press("Escape");
  await expect(button).toBeFocused();
  await expect(reading).toHaveCSS("width", "736px");
  await expect(messages).toHaveCSS("width", "736px");
  expect((await header.boundingBox())!.width).toBeGreaterThan(736);
  await expect(sidebar).toHaveCSS("width", "288px");
  await expect(row).toHaveCSS("height", "28px");
  await expect(row).toHaveCSS("font-size", "14px");
  await expect(roomHeading).toHaveText(title);
  await expect(draft).toHaveValue("확인할 납기를 작성 중입니다.");

  await page.reload();
  await expect(sidebar).toHaveCSS("width", "288px");
  await expect(row).toHaveCSS("height", "28px");
  await expect(reading).toHaveCSS("width", "736px");
  await button.click();
  await choose("Reading width", "Full");
  await choose("List width", "Narrow");
  await choose("Row spacing", "Roomy");
  await page.keyboard.press("Escape");
  await expect(sidebar).toHaveCSS("width", "200px");
  await expect(row).toHaveCSS("height", "40px");
  expect((await reading.boundingBox())!.width).toBeGreaterThan(960);
  // Reproduce a non-overlay scrollbar and a transcript taller than its viewport.
  const scrollFixture = await page.addStyleTag({
    content:
      '*::-webkit-scrollbar { width: 17px } [data-reading-column="messages"]::after { content: ""; display: block; height: 150vh }',
  });
  const viewport = page.getByRole("region", { name: "채팅 메시지" });
  await expect
    .poll(() => viewport.evaluate((el) => el.scrollHeight - el.clientHeight))
    .toBeGreaterThan(0);
  const textBounds = (await messages.boundingBox())!;
  const composerBounds = (await reading.boundingBox())!;
  expect(Math.abs(textBounds.x - composerBounds.x)).toBeLessThanOrEqual(1);
  expect(Math.abs(textBounds.width - composerBounds.width)).toBeLessThanOrEqual(1);
  await scrollFixture.evaluate((el) => el.parentNode?.removeChild(el));
  await button.click();
  await page.setViewportSize({ width: 720, height: 520 });
  await expect(panel).toBeVisible();
  await expect(sidebar).toBeHidden();
  await expect(group("Row spacing").getByRole("radio", { name: "Roomy" })).toBeChecked();
  await choose("Interface size", "125%");
  await choose("Chat font", "System serif");
  await choose("Chat text size", "18 px");
  await expect(panel.getByText("거래처 공지에서 바뀐 납기일을 확인했습니다.")).toHaveCSS("font-size", "22.5px");
  await expect(page.locator("html")).toHaveCSS("font-size", "20px");
  await expectNoHorizontalOverflow(panel);
  await page.keyboard.press("Escape");
  await expect(button).toBeFocused();
  await expect(draft).toHaveCSS("font-size", "22.5px");
  await expect(draft).toHaveCSS("font-family", /ui-serif/);
  const opener = page.getByRole("button", { name: "채팅방 목록 열기" });
  await opener.click();
  const drawer = page.getByRole("dialog", { name: "Conversations" });
  await expect(drawer).toHaveCSS("width", "250px");
  await page.keyboard.press("Escape");
  await expect(opener).toBeFocused();
  await expectNoHorizontalOverflow(page.locator("html"));

  await page.goto("/settings");
  await expect(page).toHaveURL(/\/settings\/appearance$/);
  await expect(page.getByRole("radio", { name: "18 px" })).toBeChecked();
  await expect(page.getByRole("radio", { name: "System serif" })).toBeChecked();
  await expect(page.getByRole("radio", { name: "125%" })).toBeChecked();
  await page.setViewportSize({ width: 320, height: 640 });
  const extraLarge = page.getByRole("radio", { name: "150%" });
  await extraLarge.focus();
  await page.keyboard.press("Space");
  await expect(extraLarge).toBeChecked();
  await expectNoHorizontalOverflow(page.locator("html"));
  await expectNoHorizontalOverflow(page.getByRole("main"));
  await page.getByRole("button", { name: "Restore chat defaults" }).click();
  await expect(extraLarge).toBeChecked();
  await expect(page.getByRole("radio", { name: "Roomy" })).toBeChecked();
  await page.getByRole("button", { name: "Restore interface defaults" }).click();
  await page.getByRole("button", { name: "Restore list defaults" }).click();
  await page.goto("/chat");
  await page.setViewportSize({ width: 1320, height: 860 });
  await expect(sidebar).toHaveCSS("width", "240px");
  await expect(row).toHaveCSS("height", "32px");
  await expect(reading).toHaveCSS("width", "960px");
});

for (const theme of ["light", "dark"] as const) {
  test(`v2 chat and room workbench fit the minimum desktop viewport in ${theme}`, async ({
    page,
  }, testInfo) => {
    await page.setViewportSize({ width: 720, height: 520 });
    await openChat(page, theme);

    const input = page.getByRole("textbox", { name: "CLI 입력" });
    const send = page.getByRole("button", { name: "Claude Code로 보내기" });
    await input.fill("합성 문서와 예약의 다음 작업을 확인해 주세요.");
    await expect(send).toBeEnabled();
    await expect(input).toHaveAccessibleDescription(/외부 추론 · claude-opus-5-5/);
    const composer = input.locator("xpath=ancestor::form");
    await expect(composer).toHaveCSS("padding-top", "6px");
    await expect(composer).toHaveCSS("border-top-left-radius", "12px");
    await expect.poll(async () => Math.round((await send.boundingBox())!.height)).toBe(36);
    const initials = page.getByText("DE", { exact: true });
    await expect(initials).toBeVisible();
    expect(
      await initials.evaluate((node) => {
        const style = getComputedStyle(node);
        return style.color !== style.backgroundColor;
      }),
    ).toBe(true);
    await expectNoHorizontalOverflow(page.locator("html"));
    await page.screenshot({ path: testInfo.outputPath("chat.png") });

    const workbench = page.getByRole("button", { name: "방 작업" });
    await workbench.click();
    const sheet = page.getByRole("dialog", { name: "방 작업" });
    await sheet.getByRole("button", { name: "작업용 채팅방 만들기" }).click();
    await expect(sheet.getByRole("tab", { name: "문서", exact: true })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    await expectNoHorizontalOverflow(sheet);
    await page.screenshot({ path: testInfo.outputPath("workbench.png") });
    await page.keyboard.press("Escape");
    await expect(sheet).toBeHidden();
    await expect(workbench).toBeFocused();
  });
}

test("room tabs reflow and resume the same waiting schedule once", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 320, height: 600 });
  await openChat(page, "dark");
  const ruleId = randomUUID();
  const longTitle = "아주 긴 거래처 공지 제목과 다음 실행 기록을 함께 확인하는 업무 예약";
  let resumed: string[] = [];
  await page.route("**/api/workbench/conversations/*/monitors", (route) =>
    route.fulfill({
      json: [
        {
          id: ruleId,
          name: longTitle,
          url: "https://example.test/notices/" + "submission".repeat(8),
          selector: "main",
          timezone: "Asia/Seoul",
          interval_minutes: 60,
          enabled: true,
          next_due: "2026-11-26T00:00:00Z",
          last_status: resumed.length ? "CHANGED" : "WAITING_AUTH",
          missed_count: 0,
        },
      ],
    }),
  );
  await page.route(`**/monitors/${ruleId}/resume`, (route) => {
    resumed = [...resumed, route.request().method()];
    return route.fulfill({ json: { id: ruleId } });
  });
  await page.getByRole("button", { name: "방 작업" }).click();
  const sheet = page.getByRole("dialog", { name: "방 작업" });
  await sheet.getByRole("button", { name: "작업용 채팅방 만들기" }).click();
  const documents = sheet.getByRole("tab", { name: "문서", exact: true });
  const webMonitor = sheet.getByRole("tab", { name: "예약", exact: true });
  await documents.focus();
  await page.keyboard.press("ArrowRight");
  await expect(webMonitor).toBeFocused();
  await expect(webMonitor).toHaveAttribute("aria-selected", "true");
  await expect(sheet.getByRole("heading", { name: longTitle })).toBeVisible();
  const resume = sheet.getByRole("button", { name: "로그인 완료 · 재개" });
  await resume.scrollIntoViewIfNeeded();
  await expectNoHorizontalOverflow(page.locator("html"));
  await expectNoHorizontalOverflow(sheet);
  await page.screenshot({ path: testInfo.outputPath("monitor-reflow.png") });

  // Text resize and 320 CSS px reflow are checked independently.
  await page.setViewportSize({ width: 720, height: 520 });
  await page.addStyleTag({ content: ":root { font-size: 200% !important; }" });
  await expect
    .poll(() => page.locator("html").evaluate((node) => getComputedStyle(node).fontSize))
    .toBe("32px");
  await expectNoHorizontalOverflow(sheet);
  await resume.scrollIntoViewIfNeeded();
  await resume.focus();
  await expect(resume).toBeFocused();
  await page.screenshot({ path: testInfo.outputPath("monitor-200percent.png") });
  await page.keyboard.press("Enter");
  await expect(resume).toBeHidden();
  expect(resumed).toEqual(["POST"]);
});

test("keyboard theme selection applies across the product and nav marks one route", async ({
  page,
}) => {
  await page.setViewportSize({ width: 720, height: 520 });
  await openChat(page, "light");
  const navigation = page.getByRole("navigation", { name: "Quick navigation" });
  await expect(navigation.locator('[aria-current="page"]')).toHaveCount(1);
  await expect(navigation.getByRole("link", { name: "Chat" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  const menu = page.getByRole("button", { name: "Open navigation menu" });
  await menu.focus();
  await page.keyboard.press("Enter");
  const drawer = page.getByRole("dialog", { name: "pooka" });
  await expect(drawer).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();
  await expect(menu).toBeFocused();

  const search = navigation.getByRole("button", { name: "Search" });
  await search.click();
  const palette = page.getByRole("dialog", { name: "Command palette" });
  await expect(palette).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(palette).toBeHidden();
  await expect(search).toBeFocused();

  await page.goto("/settings/appearance");
  const themes = page.getByRole("radiogroup", { name: "Color scheme" });
  const system = themes.getByRole("radio", { name: "System" });
  await expect(system).toBeChecked();
  await system.focus();
  await page.keyboard.press("ArrowLeft");
  const dark = themes.getByRole("radio", { name: "Dark" });
  await expect(dark).toBeFocused();
  await expect(dark).toBeChecked();
  await page.emulateMedia({ forcedColors: "active" });
  await expect(themes.getByText("Dark", { exact: true }).locator("svg").last()).toHaveCSS(
    "visibility",
    "visible",
  );
  await expect(themes.getByText("System", { exact: true }).locator("svg").last()).toHaveCSS(
    "visibility",
    "hidden",
  );
  await expect(page.locator("html")).toHaveClass(/\bdark\b/);
  await page.goto("/chat");
  await expect(page.locator("html")).toHaveClass(/\bdark\b/);
  await expectNoHorizontalOverflow(page.locator("html"));
});

test("the narrow room drawer opens after collapsing the desktop room list", async ({ page }) => {
  await page.setViewportSize({ width: 1320, height: 860 });
  await openChat(page, "light");
  await page.getByRole("button", { name: "Collapse conversations sidebar" }).click();
  await expect(page.getByRole("button", { name: "Expand conversations sidebar" })).toBeVisible();
  await page.setViewportSize({ width: 720, height: 520 });
  const open = page.getByRole("button", { name: "채팅방 목록 열기" });
  await open.focus();
  await page.keyboard.press("Enter");
  const drawer = page.getByRole("dialog", { name: "Conversations" });
  await expect(drawer).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();
  await expect(open).toBeFocused();

  await open.click();
  await expect(drawer).toBeVisible();
  await page.setViewportSize({ width: 1320, height: 860 });
  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();
  await expect(page.getByRole("heading", { name: "새 대화" })).toBeFocused();

  await page.setViewportSize({ width: 720, height: 520 });
  await page.getByRole("button", { name: "Open navigation menu" }).click();
  const navigation = page.getByRole("dialog", { name: "pooka" });
  await expect(navigation).toBeVisible();
  await page.setViewportSize({ width: 1320, height: 860 });
  await page.keyboard.press("Escape");
  await expect(navigation).toBeHidden();
  await expect(page.getByRole("link", { name: "pooka", exact: true })).toBeFocused();
});
