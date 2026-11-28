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
  const button = page.getByRole("button", { name: "Appearance settings" });
  const panel = page.getByRole("dialog", { name: "Appearance settings" });
  const reading = page.locator('[data-reading-column="composer"]');
  const messages = page.locator('[data-reading-column="messages"]');
  const header = page.getByRole("region", { name: "Agent conversation" }).locator("header").first();
  const slider = (label: string) => page.getByRole("slider", { name: label, exact: true });
  const range = (label: string, value: number) => setValue(slider(label), String(value));
  await expect(sidebar).toHaveCSS("width", "240px");
  await expect(sidebar.getByRole("button", { name: "Workspace layout" })).toHaveCount(0);
  await expect(row).toHaveCSS("height", "32px");
  await expect(reading).toHaveCSS("width", "960px");
  await button.focus();
  await page.keyboard.press("Enter");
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
  await expect(row).toHaveCSS("height", "28px");
  await expect(row).toHaveCSS("font-size", "14px");
  await expect(roomHeading).toHaveText(title);
  await expect(draft).toHaveValue("확인할 납기를 작성 중입니다.");

  await page.reload();
  await expect(sidebar).toHaveCSS("width", "287px");
  await expect(row).toHaveCSS("height", "28px");
  await expect(reading).toHaveCSS("width", "735px");
  await button.click();
  await panel.getByRole("checkbox", { name: "Use full chat width" }).check();
  await range("List width", 200);
  await range("Row spacing", 40);
  await page.keyboard.press("Escape");
  await expect(sidebar).toHaveCSS("width", "200px");
  await expect(row).toHaveCSS("height", "40px");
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
  await scrollFixture.evaluate((el) => el.parentNode?.removeChild(el));
  await button.click();
  await page.setViewportSize({ width: 720, height: 520 });
  await expect(panel).toBeVisible();
  await expect(sidebar).toBeHidden();
  await expect(slider("Row spacing")).toHaveValue("40");
  await range("Interface size", 125);
  await panel.getByRole("combobox", { name: "Chat font" }).selectOption("custom");
  await panel.getByRole("textbox", { name: "Installed font family" }).fill("Georgia");
  await panel.getByRole("button", { name: "Apply font" }).click();
  await setValue(panel.getByLabel("Theme accent color"), "#174a63");
  await expect(page.locator("html")).toHaveCSS("--pooka-action", "#174a63");
  await range("Chat line spacing", 160);
  await range("Chat text size", 18);
  await expect(panel.getByText("The supplier notice confirms a revised delivery date.")).toHaveCSS("font-size", "22.5px");
  await expect(page.locator("html")).toHaveCSS("font-size", "20px");
  await expectNoHorizontalOverflow(panel);
  await page.keyboard.press("Escape");
  await expect(button).toBeFocused();
  await expect(draft).toHaveCSS("font-size", "22.5px");
  await expect(draft).toHaveCSS("font-family", /Georgia/);
  const opener = page.getByRole("button", { name: "Open conversations" });
  await opener.click();
  const drawer = page.getByRole("dialog", { name: "Conversations" });
  await expect(drawer).toHaveCSS("width", "250px");
  await page.keyboard.press("Escape");
  await expect(opener).toBeFocused();
  await expectNoHorizontalOverflow(page.locator("html"));

  await page.goto("/settings");
  await expect(page).toHaveURL(/\/settings\/appearance$/);
  await expect(slider("Chat text size")).toHaveValue("18");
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
  await page.getByRole("button", { name: "Restore chat defaults" }).click();
  await expect(extraLarge).toHaveValue("151");
  await expect(slider("Row spacing")).toHaveValue("40");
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

    const input = page.getByRole("textbox", { name: "CLI input" });
    const send = page.getByRole("button", { name: "Send to Claude Code" });
    await input.fill("합성 문서와 예약의 다음 작업을 확인해 주세요.");
    await expect(send).toBeEnabled();
    await expect(input).toHaveAccessibleDescription(/External processing · claude-opus-5-5/);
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

    const workbench = page.getByRole("button", { name: "Room work" });
    await workbench.click();
    const sheet = page.getByRole("dialog", { name: "Room work" });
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

test("room tabs reflow and resume the same waiting schedule once", async ({ page }, testInfo) => {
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
  await page.getByRole("button", { name: "Room work" }).click();
  const sheet = page.getByRole("dialog", { name: "Room work" });
  await sheet.getByRole("button", { name: "Create a work conversation" }).click();
  const documents = sheet.getByRole("tab", { name: "Documents", exact: true });
  const webMonitor = sheet.getByRole("tab", { name: "Schedules", exact: true });
  await documents.focus();
  await page.keyboard.press("ArrowRight");
  await expect(webMonitor).toBeFocused();
  await expect(webMonitor).toHaveAttribute("aria-selected", "true");
  await expect(sheet.getByRole("heading", { name: longTitle })).toBeVisible();
  const resume = sheet.getByRole("button", { name: "Signed in · Resume" });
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
  const open = page.getByRole("button", { name: "Open conversations" });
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
  await expect(page.getByRole("heading", { name: "New conversation" })).toBeFocused();

  await page.setViewportSize({ width: 720, height: 520 });
  await page.getByRole("button", { name: "Open navigation menu" }).click();
  const navigation = page.getByRole("dialog", { name: "pooka" });
  await expect(navigation).toBeVisible();
  await page.setViewportSize({ width: 1320, height: 860 });
  await page.keyboard.press("Escape");
  await expect(navigation).toBeHidden();
  await expect(page.getByRole("link", { name: "pooka", exact: true })).toBeFocused();
});

test("local storage settings save range and memory limits through the actual API", async ({ page }) => {
  await openChat(page, "light");
  const before = await (await page.request.get("/api/workbench/storage")).json();
  try {
    await page.goto("/settings/runtime");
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
  const opener = page.getByRole("button", { name: "Appearance settings" });
  await opener.click();
  const dialog = page.getByRole("dialog", { name: "Appearance settings" });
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

test("workspace dividers share the active palette and line up across the chat columns", async ({
  page,
}, testInfo) => {
  await page.setViewportSize({ width: 1320, height: 860 });
  await openChat(page, "dark");

  const appBar = page.getByRole("banner").locator(".workspace-toolbar");
  const roomBar = page.getByRole("region", { name: "Agent conversation" }).locator("header");
  const sidebar = page.locator("aside[data-room-width]");
  const sidebarBar = sidebar.locator(".workspace-toolbar");
  const divider = (locator: Locator) =>
    locator.evaluate((element) => {
      const line = getComputedStyle(element, "::after");
      return {
        color: line.borderBottomColor,
        width: line.borderBottomWidth,
        y: element.getBoundingClientRect().bottom,
      };
    });

  async function expectAligned(listBar: Locator) {
    const [app, room, list] = await Promise.all([divider(appBar), divider(roomBar), divider(listBar)]);
    expect(app.width).toBe("1px");
    expect(room.width).toBe("1px");
    expect(list.width).toBe("1px");
    expect([app.color, room.color, list.color]).toEqual([app.color, app.color, app.color]);
    expect(room.y).toBeCloseTo(list.y, 1);
  }

  await expect(sidebarBar).toBeVisible();
  const initialColor = (await divider(appBar)).color;
  await expectAligned(sidebarBar);
  const opener = page.getByRole("button", { name: "Appearance settings" });
  await opener.click();
  const panel = page.getByRole("dialog", { name: "Appearance settings" });
  await panel.getByRole("combobox", { name: "Dark theme" }).selectOption("nord");
  await setValue(panel.getByRole("slider", { name: "Interface size", exact: true }), "125");
  await page.keyboard.press("Escape");
  await expect(page.locator("html")).toHaveCSS("font-size", "20px");
  await expect.poll(async () => (await divider(appBar)).color).not.toBe(initialColor);

  await expectAligned(sidebarBar);
  expect(await sidebar.evaluate((element) => getComputedStyle(element).borderRightColor))
    .toBe((await divider(appBar)).color);
  await page.screenshot({ path: testInfo.outputPath("aligned-nord-toolbars.png") });

  await page.getByRole("button", { name: "Collapse conversations sidebar" }).click();
  const expand = page.getByRole("button", { name: "Expand conversations sidebar" });
  await expect(expand).toBeVisible();
  await expectAligned(expand.locator(".."));
  await expand.click();

  await page.setViewportSize({ width: 720, height: 520 });
  await page.getByRole("button", { name: "Open conversations" }).click();
  const drawerBar = page.getByRole("dialog", { name: "Conversations" }).locator(".workspace-toolbar");
  const appToolbar = page.locator("header > .workspace-toolbar");
  expect((await divider(drawerBar)).color).toBe((await divider(appToolbar)).color);
  await page.emulateMedia({ forcedColors: "active" });
  expect((await divider(drawerBar)).width).toBe("1px");
  expect((await divider(drawerBar)).color).toBe((await divider(appToolbar)).color);
});
