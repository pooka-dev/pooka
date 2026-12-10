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
  await page.context().addCookies([{ name: "pooka_locale", value: "en", url: test.info().project.use.baseURL! }]);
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

const destinationIcon = (scope: Locator) =>
  scope.locator("button[aria-pressed] > svg").first().evaluate((svg) => ({
    width: svg.getBoundingClientRect().width,
    text: parseFloat(getComputedStyle(svg.parentElement!).fontSize),
  }));

const setValue = async (input: Locator, value: string) => {
  await input.evaluate((el: HTMLInputElement, next) => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(el, next);
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }, value);
  await expect(input).toHaveValue(value);
};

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
  const draft = page.getByRole("textbox", { name: "CLI input" });
  await draft.fill("확인할 납기를 작성 중입니다.");
  const button = page.getByRole("button", { name: "More chat actions" });
  const panel = page.getByRole("dialog", { name: "Settings" });
  const reading = page.locator('[data-reading-column="composer"]');
  const messages = page.locator('[data-reading-column="messages"]');
  const header = page.getByRole("region", { name: "Agent conversation" }).locator("header").first();
  const slider = (label: string) => page.getByRole("slider", { name: label, exact: true });
  const range = (label: string, value: number) => setValue(slider(label), String(value));
  await expect(sidebar).toHaveCSS("width", "240px");
  await expect(sidebar.getByRole("button", { name: "Workspace layout" })).toHaveCount(0);
  await expect.poll(async () => (await row.boundingBox())!.height).toBeGreaterThanOrEqual(32);
  const icon = await destinationIcon(sidebar);
  expect(icon.text).toBe(12);
  expect(icon.width).toBeCloseTo(16, 1);
  await expect(reading).toHaveCSS("width", "960px");
  await button.press("Enter");
  await page.getByRole("menuitem", { name: "Appearance settings" }).press("Enter");
  await range("List width", 287);
  await range("Row spacing", 28);
  await range("Reading width", 735);
  await page.screenshot({ path: testInfo.outputPath("workspace-layout.png") });
  await page.keyboard.press("Escape");
  await expect(button).toBeFocused();
  await expect(reading).toHaveCSS("width", "735px");
  await expect(messages).toHaveCSS("width", "735px");
  expect((await header.boundingBox())!.width).toBeGreaterThan(735);
  await expect(sidebar).toHaveCSS("width", "287px");
  await expect.poll(async () => (await row.boundingBox())!.height).toBeGreaterThanOrEqual(28);
  await expect(row).toHaveCSS("font-size", "12px");
  await expect(roomHeading).toHaveText(title);
  await expect(draft).toHaveValue("확인할 납기를 작성 중입니다.");

  await page.reload();
  await expect(sidebar).toHaveCSS("width", "287px");
  await expect.poll(async () => (await row.boundingBox())!.height).toBeGreaterThanOrEqual(28);
  await expect(reading).toHaveCSS("width", "735px");
  await button.click();
  await page.getByRole("menuitem", { name: "Appearance settings" }).click();
  await panel.getByRole("checkbox", { name: "Use full chat width" }).check();
  await range("List width", 200);
  await range("Row spacing", 40);
  await page.keyboard.press("Escape");
  await expect(sidebar).toHaveCSS("width", "200px");
  await expect.poll(async () => (await row.boundingBox())!.height).toBeGreaterThanOrEqual(40);
  expect((await reading.boundingBox())!.width).toBeGreaterThan(960);
  // Reproduce a non-overlay scrollbar and a transcript taller than its viewport.
  const scrollFixture = await page.addStyleTag({
    content:
      '*::-webkit-scrollbar { width: 17px } [data-reading-column="messages"]::after { content: ""; display: block; height: 150vh }',
  });
  const viewport = page.getByRole("region", { name: "Chat messages" });
  await expect
    .poll(() => viewport.evaluate((el) => el.scrollHeight - el.clientHeight))
    .toBeGreaterThan(0);
  const textBounds = (await messages.boundingBox())!;
  const composerBounds = (await reading.boundingBox())!;
  expect(Math.abs(textBounds.x - composerBounds.x)).toBeLessThanOrEqual(1);
  expect(Math.abs(textBounds.width - composerBounds.width)).toBeLessThanOrEqual(1);
  await viewport.focus();
  await page.keyboard.press("PageDown");
  await expect.poll(() => viewport.evaluate((el) => el.scrollTop)).toBeGreaterThan(0);
  expect(await page.evaluate(() => {
    const root = document.scrollingElement!;
    return [root.scrollTop, root.scrollHeight - root.clientHeight, root.scrollWidth - root.clientWidth];
  })).toEqual([0, 0, 0]);
  await scrollFixture.evaluate((el) => el.parentNode?.removeChild(el));
  await button.click();
  await page.getByRole("menuitem", { name: "Appearance settings" }).click();
  await page.setViewportSize({ width: 720, height: 520 });
  await expect(panel).toBeVisible();
  await expect(sidebar).toBeHidden();
  await expect(slider("Row spacing")).toHaveValue("40");
  await range("Interface size", 125);
  await panel.getByRole("combobox", { name: "App font" }).selectOption("custom");
  await panel.getByRole("textbox", { name: "Installed font family" }).fill("Georgia");
  await panel.getByRole("button", { name: "Apply font" }).click();
  await setValue(panel.getByLabel("Theme accent color"), "#174a63");
  await expect(page.locator("html")).toHaveCSS("--pooka-action", "#174a63");
  await range("Chat line spacing", 160);
  await range("Base text size", 16);
  await expect(panel.getByText("The supplier notice confirms a revised delivery date.")).toHaveCSS("font-size", "20px");
  await expect(page.locator("html")).toHaveCSS("font-size", "20px");
  await expectNoHorizontalOverflow(panel);
  await page.keyboard.press("Escape");
  await expect(button).toBeFocused();
  await expect(draft).toHaveCSS("font-size", "20px");
  await expect(draft).toHaveCSS("font-family", /Georgia/);
  const opener = page.getByRole("button", { name: "Open conversations" });
  await opener.click();
  const drawer = page.getByRole("complementary", { name: "Conversations" });
  await expect(drawer).toBeVisible();
  const scaled = await destinationIcon(drawer);
  expect(scaled.text).toBe(20);
  expect(scaled.width).toBeCloseTo(26.67, 1);
  const attentionIcon = drawer.getByRole("button", { name: "Needs attention" }).locator("svg");
  expect((await attentionIcon.boundingBox())!.width).toBeCloseTo(26.67, 1);
  await page.keyboard.press("Escape");
  await expect(opener).toBeFocused();
  await expectNoHorizontalOverflow(page.locator("html"));

  await page.goto("/settings");
  await expect(page).toHaveURL(/\/settings\/runtime$/);
  await page.goto("/settings/appearance");
  await expect(slider("Base text size")).toHaveValue("16");
  await expect(slider("Chat line spacing")).toHaveValue("160");
  await expect(page.locator("html")).toHaveCSS("--pooka-action", "#174a63");
  await page.getByRole("checkbox", { name: "Use full chat width" }).uncheck();
  await expect(slider("Reading width")).toHaveValue("735");
  await expect(page.getByRole("textbox", { name: "Installed font family" })).toHaveValue("Georgia");
  await expect(slider("Interface size")).toHaveValue("125");
  await page.setViewportSize({ width: 320, height: 640 });
  const extraLarge = slider("Interface size");
  await range("Interface size", 151);
  await expectNoHorizontalOverflow(page.locator("html"));
  await expectNoHorizontalOverflow(page.getByRole("main"));
  await page.getByRole("button", { name: "Restore text defaults" }).click();
  await expect(slider("Base text size")).toHaveValue("12");
  await expect(page.getByRole("combobox", { name: "App font" })).toHaveValue("app");
  await expect(extraLarge).toHaveValue("151");
  await expect(slider("Row spacing")).toHaveValue("40");
  await page.getByRole("button", { name: "Restore interface defaults" }).click();
  await page.getByRole("button", { name: "Restore list defaults" }).click();
  await page.goto("/chat");
  await page.setViewportSize({ width: 1320, height: 860 });
  await expect(sidebar).toHaveCSS("width", "240px");
  await expect.poll(async () => (await row.boundingBox())!.height).toBeGreaterThanOrEqual(32);
  await expect(reading).toHaveCSS("width", "960px");
});

for (const theme of ["light", "dark"] as const) {
  test(`v2 chat and room workbench fit the minimum desktop viewport in ${theme}`, async ({
    page,
  }, testInfo) => {
    await page.setViewportSize({ width: 720, height: 520 });
    await openChat(page, theme);

    const input = page.getByRole("textbox", { name: "CLI input" });
    const send = page.getByRole("button", { name: "Send to Claude Code" });
    await input.fill("합성 문서와 예약의 다음 작업을 확인해 주세요.");
    await expect(send).toBeEnabled();
    await expect(input).toHaveAccessibleDescription("Detected personal data is masked on this device");
    const composer = input.locator("xpath=ancestor::form");
    await expect(composer).toHaveCSS("padding-top", "8px");
    await expect(composer).toHaveCSS("border-top-left-radius", "8px");
    await expect.poll(async () => Math.round((await send.boundingBox())!.height)).toBe(32);
    await expectNoHorizontalOverflow(page.locator("html"));
    await page.screenshot({ path: testInfo.outputPath("chat.png") });

    const conversations = page.getByRole("button", { name: "Open conversations" });
    await conversations.click();
    const drawer = page.getByRole("complementary", { name: "Conversations" });
    const initials = drawer.getByText("DE", { exact: true });
    await expect(initials).toBeVisible();
    expect(
      await initials.evaluate((node) => {
        const style = getComputedStyle(node);
        return style.color !== style.backgroundColor;
      }),
    ).toBe(true);
    await page.keyboard.press("Escape");
    await expect(drawer).toBeHidden();
    await expect(conversations).toBeFocused();

    const workbench = page.getByRole("button", { name: "Open document work" });
    await workbench.click();
    const sheet = page.getByRole("complementary", { name: "Document work" });
    await sheet.getByRole("button", { name: "Create a work conversation" }).click();
    await expect(sheet.getByRole("tab", { name: "Documents", exact: true })).toHaveAttribute(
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

test("a short stacked window keeps the composer last and switches between chat and work", async ({ page }) => {
  await page.setViewportSize({ width: 720, height: 520 });
  await openChat(page, "light");
  const room = await (await page.request.post("/api/conversations", { data: { title: "12월 납품 현황" } })).json();
  await page.goto(`/chat?id=${room.id}`);
  const input = page.getByRole("textbox", { name: "CLI input" });
  await input.fill("전환 중에도 남는 초안");
  const footer = page.locator('footer[data-workspace-footer="chat"]');
  const grid = page.locator("[data-workspace-grid]");
  await page.getByRole("button", { name: "Open document work" }).click();
  await expect(page.getByRole("complementary", { name: "Document work" })).toBeVisible();
  await expect(grid.locator("xpath=..")).toHaveAttribute("data-workspace-chat-slot");
  expect((await footer.boundingBox())!.y).toBeGreaterThanOrEqual((await grid.boundingBox())!.y + (await grid.boundingBox())!.height - 1);

  const more = page.getByRole("button", { name: "More chat actions" });
  await more.click();
  await page.getByRole("menuitem", { name: "Appearance settings" }).click();
  // Settings cover the window and leave the stacked chat and work grid as it was underneath.
  const panel = page.getByRole("dialog", { name: "Settings" });
  await setValue(panel.getByRole("slider", { name: "Interface size" }), "125");
  await panel.getByRole("button", { name: "Easier to read" }).click();
  await expect(panel.getByRole("slider", { name: "Base text size" })).toHaveValue("14");
  await expect(panel.getByRole("button", { name: "Easier to read" })).toHaveAttribute("aria-pressed", "true");
  await panel.getByRole("button", { name: "Standard" }).click();
  await expect(panel.getByRole("slider", { name: "Base text size" })).toHaveValue("13");
  await panel.getByRole("button", { name: "Compact" }).click();
  await expect(panel.getByRole("slider", { name: "Base text size" })).toHaveValue("12");
  await page.keyboard.press("Escape");
  await expect(more).toBeFocused();

  const view = page.getByRole("group", { name: "Chat and work view" });
  await expect(view.getByRole("button", { name: "Work" })).toHaveAttribute("aria-pressed", "true");
  await expect(footer).toBeHidden();
  await view.getByRole("button", { name: "Chat" }).click();
  await expect(footer).toBeVisible();
  await expect(grid).toBeHidden();
  await expect(input).toHaveValue("전환 중에도 남는 초안");
  await view.getByRole("button", { name: "Work" }).click();
  await more.click();
  await page.getByRole("menuitem", { name: "Appearance settings" }).click();
  await panel.getByRole("button", { name: "Restore interface defaults" }).click();
  await page.keyboard.press("Escape");
  await expect(view).toBeHidden();
  await expect(footer).toBeVisible();
  await expectNoHorizontalOverflow(page.locator("html"));
});

test("a narrow schedule view resumes the same waiting occurrence once", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 600 });
  await openChat(page, "dark");
  const ruleId = randomUUID();
  const selectedRun = randomUUID();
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
          active_id: resumed.length ? null : selectedRun,
          missed_count: 0,
        },
      ],
    }),
  );
  await page.route(`**/monitors/${ruleId}/resume?expected_run=*`, (route) => {
    expect(new URL(route.request().url()).searchParams.get("expected_run")).toBe(selectedRun);
    resumed = [...resumed, route.request().method()];
    return route.fulfill({ json: { id: ruleId } });
  });
  await page.getByRole("button", { name: "Open document work" }).click();
  await page.getByRole("button", { name: "Create a work conversation" }).click();
  await page.keyboard.press("Escape");
  await page.locator("[data-room-list-opener]").click();
  const schedule = page.getByRole("button", { name: "Schedules", exact: true });
  await schedule.click();
  const sheet = page.getByRole("region", { name: "Scheduled work" });
  await expect(sheet.getByRole("heading", { name: longTitle })).toBeVisible();
  const resume = sheet.getByRole("button", { name: "Signed in · Resume" });
  await resume.scrollIntoViewIfNeeded();
  await expectNoHorizontalOverflow(page.locator("html"));
  await expectNoHorizontalOverflow(sheet);
  await resume.press("Enter");
  await expect(resume).toBeHidden();
  expect(resumed).toEqual(["POST"]);
});

test("the narrow workspace keeps search and settings reachable and applies keyboard theme selection", async ({
  page,
}) => {
  await page.setViewportSize({ width: 720, height: 520 });
  await openChat(page, "light");
  const roomTitle = "Weekly delivery register";
  expect((await page.request.post("/api/conversations", { data: { title: roomTitle } })).ok()).toBeTruthy();
  const menu = page.getByRole("button", { name: "Open conversations" });
  const drawer = page.getByRole("complementary", { name: "Conversations" });
  await menu.click();
  await drawer.getByRole("button", { name: "Search" }).click();
  const palette = page.getByRole("complementary", { name: "Command palette" });
  await palette.getByRole("option", { name: roomTitle }).click();
  await expect(drawer).toBeHidden();
  await expect(page.getByRole("heading", { name: roomTitle })).toBeVisible();

  await menu.click();
  await drawer.getByRole("button", { name: "Account" }).click();
  await page.getByRole("menuitem", { name: "Settings", exact: true }).click();
  const settings = page.getByRole("dialog", { name: "Settings" });
  await expect(settings).toBeVisible();
  await expect(page).toHaveURL(/[?&]settings=runners/);
  await settings.getByRole("navigation", { name: "Settings sections" }).getByRole("button", { name: "Display" }).click();
  await expect(page).toHaveURL(/[?&]settings=appearance/);
  const themes = settings.getByRole("radiogroup", { name: "Color scheme" });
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
  await settings.getByRole("button", { name: "Close settings" }).click();
  await expect(settings).toBeHidden();
  // The chat underneath is as it was: the drawer that opened settings is still open.
  await expect(drawer.getByRole("button", { name: "Account" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(menu).toBeVisible();
  await expect(page.locator("html")).toHaveClass(/\bdark\b/);
  await expectNoHorizontalOverflow(page.locator("html"));
});

test("the desktop sidebar stays folded and the narrow room drawer opens by keyboard", async ({ page }) => {
  await page.setViewportSize({ width: 1320, height: 860 });
  await openChat(page, "light");
  const sidebar = page.getByRole("complementary", { name: "Conversations" });
  const collapse = page.getByRole("button", { name: "Collapse conversations sidebar" });
  const expand = page.getByRole("button", { name: "Expand conversations sidebar" });
  const composer = page.getByRole("textbox", { name: "CLI input" });
  await expect(collapse).toBeEnabled();
  await composer.fill("A message still in progress");
  await page.keyboard.press("ControlOrMeta+b");
  await expect(expand).toBeFocused();
  await expect(sidebar).toBeHidden();
  await expect(composer).toHaveValue("A message still in progress");
  await page.reload();
  await expect(expand).toBeVisible();
  await page.setViewportSize({ width: 720, height: 520 });
  const open = page.getByRole("button", { name: "Open conversations" });
  await open.focus();
  await page.keyboard.press("ControlOrMeta+b");
  const drawer = page.getByRole("complementary", { name: "Conversations" });
  await expect(drawer).toBeVisible();
  await page.keyboard.press("ControlOrMeta+b");
  await expect(drawer).toBeHidden();
  await expect(open).toBeFocused();

  await page.setViewportSize({ width: 1320, height: 860 });
  await expand.click();
  await sidebar.getByRole("button", { name: "Schedules", exact: true }).click();
  await collapse.click();
  await expect(expand).toBeFocused();
  await expect(page.getByRole("heading", { name: "Scheduled work" })).toBeVisible();
});

test("local storage settings save range and memory limits through the actual API", async ({ page }) => {
  await openChat(page, "light");
  const before = await (await page.request.get("/api/workbench/storage")).json();
  try {
    await page.goto("/settings/app");
    await page.getByRole("spinbutton", { name: "Temporary Output Memory Limit (MiB)" }).fill("16");
    await page.getByRole("spinbutton", { name: "Target Cache Size per SQLite Connection (KiB)" }).fill("3072");
    const threshold = page.getByRole("slider", { name: "Storage Warning and Temporary Output Cleanup Criteria" });
    await threshold.focus();
    await page.keyboard.press("Home");
    await page.keyboard.press("ArrowRight");
    await expect(threshold).toHaveValue("51");
    await page.getByRole("button", { name: "Save Limit" }).click();
    await expect(page.getByRole("button", { name: "Save Limit" })).toBeDisabled();
    await expect.poll(async () => (await (await page.request.get("/api/workbench/storage")).json()).memory_limit_bytes)
      .toBe(16 * 1024 * 1024);
    await page.reload();
    await expect(page.getByRole("spinbutton", { name: "Target Cache Size per SQLite Connection (KiB)" })).toHaveAttribute("placeholder", "3072");
    await expect(threshold).toHaveValue("51");
  } finally {
    await page.request.put("/api/workbench/storage", { data: {
      memory_limit_bytes: before.memory_limit_bytes,
      warning_percent: before.warning_percent,
      sqlite_cache_kib: before.sqlite_cache_kib,
    } });
  }
});

test("dark palettes preview in light, follow System, and restore from the saved preference", async ({ page }) => {
  await page.setViewportSize({ width: 720, height: 600 });
  await openChat(page, "light");
  const root = page.locator("html");
  const initialBackground = await root.evaluate((element) => getComputedStyle(element).getPropertyValue("--color-background"));
  const draft = page.getByRole("textbox", { name: "CLI input" });
  await draft.fill("어두운 화면에서도 이어 쓰는 합성 초안");
  const opener = page.getByRole("button", { name: "More chat actions" });
  await opener.click();
  await page.getByRole("menuitem", { name: "Appearance settings" }).click();
  const dialog = page.getByRole("dialog", { name: "Settings" });
  const picker = dialog.getByRole("combobox", { name: "Dark theme" });
  await expect(picker.locator("option")).toHaveCount(8);
  await picker.focus();
  await expect(picker).toBeFocused();
  await picker.selectOption("dracula");
  await expect(picker).toHaveValue("dracula");
  await expect(root).toHaveCSS("--color-background", initialBackground.trim());
  await page.emulateMedia({ colorScheme: "dark" });
  await expect(root).toHaveClass(/\bdark\b/);
  await expect(root).toHaveCSS("--color-background", "#282a36");
  await expect(page.locator("body")).toHaveCSS("background-color", "rgb(40, 42, 54)");
  await expect(dialog).toHaveCSS("color", "rgb(248, 248, 242)");
  await expect(root).toHaveCSS("--pooka-syntax-keyword", "#ff79c6");
  await picker.selectOption("nord");
  await expect(root).toHaveCSS("--color-background", "#2e3440");
  await expect(root).toHaveCSS("--pooka-action", "#88c0d0");
  const accent = dialog.getByLabel("Theme accent color");
  await expect(accent).toHaveValue("#88c0d0");
  await setValue(accent, "#767676");
  await expect(root).toHaveCSS("--pooka-action", "#767676");
  await expect(root).toHaveCSS("--color-link", "#b0d6d7");
  await dialog.getByRole("button", { name: "Use theme accent" }).click();
  await expect(root).toHaveCSS("--pooka-action", "#88c0d0");
  await expect(accent).toHaveValue("#88c0d0");
  await page.keyboard.press("Escape");
  await expect(opener).toBeFocused();
  await expect(draft).toHaveValue("어두운 화면에서도 이어 쓰는 합성 초안");
  await expect(page.getByRole("button", { name: "Send to Claude Code" })).toHaveCSS("background-color", "rgb(136, 192, 208)");
  await page.goto("/settings/appearance");
  const saved = page.getByRole("combobox", { name: "Dark theme" });
  await expect(saved).toHaveValue("nord");
  await expect(root).toHaveCSS("--color-background", "#2e3440");
  await page.emulateMedia({ colorScheme: "light" });
  await expect(root).toHaveClass(/\blight\b/);
  await expect(saved).toHaveValue("nord");
  await expect(root).toHaveCSS("--color-background", initialBackground.trim());
  await page.getByRole("button", { name: "Restore interface defaults" }).click();
  await expect(saved).toHaveValue("default");
  await expectNoHorizontalOverflow(page.getByRole("main"));
});
