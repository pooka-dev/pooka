// Exercise the shipped app with a disposable local profile and a synthetic attachment.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { DatabaseSync, backup } = require("node:sqlite");
const test = require("node:test");
const { verifyBundledSkills } = require("./bundled-skills.cjs");
const { _electron } = require(
  require.resolve("playwright", {
    paths: [path.resolve(__dirname, "../frontend")],
  }),
);

const { packagedExecutable } = require("./packaged-executable.cjs");
const workspaceView = { density: "compact", roomWidth: "wide", readingWidth: "focused" };

// Simulate an installed profile using only this test's disposable data. SQLite backup
// also captures committed WAL pages if a sidecar is still finishing shutdown.
async function makePreviousProfile(fresh, previous) {
  const media = path.join(fresh, "media");
  const target = path.join(previous, "media");
  const currentDB = path.join(media, "pooka.sqlite3");
  assert.ok(fs.existsSync(currentDB));
  fs.cpSync(media, target, {
    recursive: true,
    filter: (file) =>
      ![
        currentDB,
        currentDB + "-wal",
        currentDB + "-shm",
        currentDB + "-journal",
      ].includes(file),
  });
  fs.copyFileSync(
    path.join(fresh, "signing-key"),
    path.join(previous, "signing-key"),
  );
  fs.copyFileSync(
    path.join(fresh, "workspace-view.json"),
    path.join(previous, "workspace-view.json"),
  );
  const oldDB = path.join(target, "agent_kit.sqlite3");
  const source = new DatabaseSync(currentDB, { readOnly: true });
  try {
    await backup(source, oldDB);
  } finally {
    source.close();
  }
  const old = new DatabaseSync(oldDB);
  try {
    const result = old
      .prepare("UPDATE users SET email = ? WHERE email = ?")
      .run("desktop@agentkit.example", "desktop@pooka.example");
    assert.equal(result.changes, 1);
    const missed = old.prepare("UPDATE monitor_rules SET next_due = ? WHERE name = ?")
      .run(new Date(Date.now() - 60_000).toISOString().slice(0, -1).replace("T", " ") + "000", "설치본 예약");
    assert.equal(missed.changes, 1);
  } finally {
    old.close();
  }
}

async function setReminder(page, roomId) {
  return await page.evaluate(async (room) => {
    const path = "/api/workbench/conversations/" + room + "/monitors/proposals";
    const response = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: "설치본 예약",
        url: "",
        interval_minutes: 1440,
        task: { kind: "reminder", instruction: "설치본 확인이 필요합니다." },
      }),
    });
    if (!response.ok) throw Error("Schedule proposal refused: " + response.status);
    const proposal = await response.json();
    const confirm = await fetch(path + "/" + proposal.id + "/confirm", { method: "POST" });
    if (!confirm.ok) throw Error("Schedule confirmation refused: " + confirm.status);
    return (await confirm.json()).id;
  }, roomId);
}

async function expectMissedAndStart(page, roomId, ruleId) {
  const review = page.getByRole("region", { name: "예약", exact: true });
  await review.getByRole("heading", { name: "설치본 예약" }).waitFor({ timeout: 30000 });
  assert.equal(await page.getByRole("textbox", { name: "CLI 입력" }).count(), 0);
  const path = "/api/workbench/conversations/" + roomId + "/monitors/" + ruleId + "/history";
  const count = async () =>
    page.evaluate(async (url) => {
      const response = await fetch(url);
      if (!response.ok) throw Error("Schedule results refused: " + response.status);
      return (await response.json()).filter((run) => run.status === "REMINDER_POSTED").length;
    }, path);
  assert.equal(await count(), 0);
  await review.getByRole("button", { name: "지금 한 번 실행" }).click();
  await review.waitFor({ state: "hidden" });
  await page.getByRole("button", { name: "채팅방 열기", exact: true }).click();
  await page.getByRole("heading", { name: "문서 작업", exact: true }).waitFor();
  for (let attempt = 0; attempt < 40; ++attempt) {
    if ((await count()) === 1) break;
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  assert.equal(await count(), 1);
  await page.getByRole("button", { name: "방 작업", exact: true }).click();
  const workbench = page.getByRole("dialog", { name: "방 작업" });
  await workbench.getByRole("tab", { name: "예약", exact: true }).click();
  await workbench.getByRole("button", { name: "실행 기록", exact: true }).click();
  await workbench.getByText("설치본 확인이 필요합니다.", { exact: true }).waitFor();
  await page.keyboard.press("Escape");
  await workbench.waitFor({ state: "hidden" });
}

async function approveWorkbook(page) {
  const fixtures = path.resolve(
    __dirname,
    "../backend/tests/fixtures/documents",
  );
  const cookies = page.getByRole("button", { name: "Reject optional" });
  if (await cookies.isVisible()) await cookies.click();
  await page.getByRole("button", { name: "방 작업" }).click();
  await page.getByRole("button", { name: "작업용 채팅방 만들기" }).click();
  await page
    .getByLabel("기준 통합문서 업로드")
    .setInputFiles(path.join(fixtures, "master.xlsx"));
  await page
    .getByLabel("근거 자료 업로드")
    .setInputFiles(path.join(fixtures, "notice.hwp"));
  await page.getByLabel("시트 이름").fill("Sheet1");
  await page.getByLabel("셀 주소").fill("B4");
  await page.getByRole("button", { name: "근거와 기준값 확인" }).click();
  await page
    .getByRole("checkbox", { name: /15000/ })
    .first()
    .check({ timeout: 30000 });
  await page.getByText("변경 값 직접 입력", { exact: true }).click();
  await page.getByLabel("자료형").selectOption("number");
  await page.getByLabel("새 값").fill("15000");
  await page.getByRole("button", { name: "로컬 초안 생성" }).click();
  await page.getByRole("button", { name: "검토한 초안 확정" }).click();
  const card = page.getByRole("heading", { name: "현재 확정본" }).locator("..");
  const url = await card
    .getByRole("link", { name: "다운로드" })
    .getAttribute("href");
  assert.ok(url);
  return url;
}

async function checkChatControls(page) {
  const settings = page.getByRole("button", { name: /실행기 설정/ });
  await settings.waitFor();
  await page
    .getByText("설치된 CLI와 로그인 상태를 확인하고 있습니다…")
    .waitFor({ state: "hidden", timeout: 30000 });
  if (await settings.isDisabled()) {
    assert.ok(await page.getByRole("button", { name: "CLI에 보내기" }).isDisabled());
    await page.getByRole("button", { name: "다시 점검" }).waitFor();
    return;
  }
  await settings.click();
  const effort = page.getByRole("combobox", { name: "노력 수준" });
  assert.equal(await effort.inputValue(), "medium");
  assert.deepEqual(
    await effort.locator("option").evaluateAll((options) => options.map((o) => o.value)),
    ["low", "medium", "high"],
  );
  await page.keyboard.press("Escape");
}

// Playwright has no native tray driver. Select the real Electron MenuItems from the main process.
async function captureTray(app) {
  await app.evaluate(({ Tray }) => {
    const setMenu = Tray.prototype.setContextMenu;
    Tray.prototype.setContextMenu = function (menu) {
      globalThis.smokeMenu = menu;
      return setMenu.call(this, menu);
    };
  });
}

async function selectTray(app, id, response) {
  await app.evaluate(
    async ({ dialog, BrowserWindow }, args) => {
      const item = globalThis.smokeMenu?.getMenuItemById(args.id);
      if (!item) throw Error("Tray item missing: " + args.id);
      if (typeof args.response === "number") {
        const original = dialog.showMessageBox;
        dialog.showMessageBox = async function () {
          dialog.showMessageBox = original;
          return { response: args.response, checkboxChecked: false };
        };
      }
      await item.click(item, BrowserWindow.getFocusedWindow(), {});
    },
    { id, response },
  );
}

async function checkMemoryRelease(app, page, profileInfo, approved) {
  await selectTray(app, "unload-workspace", 0);
  assert.equal(await page.evaluate(() => location.origin), profileInfo.origin);
  const closed = page.waitForEvent("close", { timeout: 15000 });
  await selectTray(app, "unload-workspace", 1);
  await closed;
  let stopped = false;
  for (let attempt = 0; attempt < 50; attempt++) {
    try {
      await fetch(profileInfo.origin + "/api/auth/me");
    } catch {
      stopped = true;
      break;
    }
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
  assert.ok(stopped, "old frontend port should close");
  assert.equal(
    (
      await fetch(
        "http://127.0.0.1:" + profileInfo.port + "/api/v1/health/live",
      )
    ).status,
    403,
  );
  const reopened = app.waitForEvent("window", { timeout: 30000 });
  await selectTray(app, "open-chat");
  const restored = await reopened;
  await restored.waitForURL(/\/chat\/?$/, { timeout: 30000 });
  await restored.getByRole("button", { name: "방 작업" }).first().waitFor();
  const result = await restored.evaluate(
    async (path) => ({
      file: (await fetch(path)).ok,
      api: window.agentKitDesktop.apiPort,
      name: (await (await fetch("/api/auth/me")).json()).full_name,
    }),
    approved,
  );
  assert.deepEqual(
    await restored.evaluate(() => window.agentKitDesktop.getWorkspaceView()),
    workspaceView,
  );
  await restored.locator('aside[data-room-width="wide"]').waitFor();
  assert.deepEqual(result, {
    file: true,
    api: profileInfo.port,
    name: "내 작업 공간",
  });
}

test(
  "installed chat, session boundary, attachment preview and restart",
  { timeout: 180000 },
  async (t) => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "pooka-smoke-"));
    t.after(() =>
      fs.rmSync(root, { recursive: true, force: true, maxRetries: 3 }),
    );
    const env = { ...process.env, DEBUG: "false" };
    delete env.ELECTRON_RUN_AS_NODE;
    const source =
      (process.env.POOKA_SMOKE_SOURCE ?? process.env.AGENT_KIT_SMOKE_SOURCE) ===
      "1";
    const executablePath = source ? require("electron") : packagedExecutable();
    const fresh = path.join(root, "pooka");
    const previous = path.join(root, "Agent Kit");
    let fileId, approved, userId, roomId, reminderId;
    for (let launch = 0; launch < 2; launch++) {
      const profile = launch === 0 ? fresh : previous;
      if (launch === 1) await makePreviousProfile(fresh, previous);
      const args = [
        ...(source ? [__dirname] : []),
        "--user-data-dir=" + profile,
      ];
      t.diagnostic("Opening local profile, launch " + (launch + 1));
      const app = await _electron.launch({
        executablePath,
        args,
        env,
        timeout: 60000,
      });
      try {
        if (launch === 0) await captureTray(app);
        const running = await app.evaluate(({ app }) => ({
          name: app.getName(),
          data: app.getPath("userData"),
          resources: process.resourcesPath,
        }));
        assert.equal(running.name, "pooka");
        assert.equal(fs.realpathSync(running.data), fs.realpathSync(profile));
        if (launch === 0 && !source) {
          verifyBundledSkills(path.join(running.resources, "runtime"));
        }
        const page = await app.firstWindow({ timeout: 60000 });
        await page.waitForURL(/\/chat\/?$/, { timeout: 60000 });
        if (launch === 1) await expectMissedAndStart(page, roomId, reminderId);
        await page.getByRole("button", { name: "방 작업" }).first().waitFor();
        await checkChatControls(page);
        const viewSettings = await page.evaluate(() => window.agentKitDesktop.getWorkspaceView());
        if (launch === 0) {
          assert.deepEqual(viewSettings, { density: "standard", roomWidth: "standard", readingWidth: "standard" });
          const layoutButton = page.locator("aside[data-room-width]").getByRole("button", { name: "Workspace layout" });
          await layoutButton.click();
          const panel = page.getByRole("dialog", { name: "Workspace layout" });
          for (const option of Object.values(workspaceView)) {
            const radio = panel.locator('input[type="radio"][value="' + option + '"]');
            await radio.focus();
            await page.keyboard.press("Space");
            assert.ok(await radio.isChecked());
          }
          await page.keyboard.press("Escape");
          assert.deepEqual(await page.evaluate(() => window.agentKitDesktop.getWorkspaceView()), workspaceView);
        } else {
          assert.deepEqual(viewSettings, workspaceView);
        }
        const profileInfo = await page.evaluate(async () => {
          const r = await fetch("/api/auth/me");
          const user = await r.json();
          return {
            name: user.full_name,
            id: user.id,
            email: user.email,
            port: window.agentKitDesktop.apiPort,
            origin: location.origin,
          };
        });
        assert.equal(profileInfo.name, "내 작업 공간");
        assert.ok(profileInfo.id);
        if (launch === 0) {
          assert.equal(profileInfo.email, "desktop@pooka.example");
          userId = profileInfo.id;
        } else {
          assert.equal(profileInfo.id, userId);
          assert.equal(profileInfo.email, "desktop@agentkit.example");
          assert.equal(
            fs.existsSync(path.join(previous, "media", "pooka.sqlite3")),
            false,
          );
          assert.deepEqual(
            fs.readFileSync(path.join(previous, "signing-key")),
            fs.readFileSync(path.join(fresh, "signing-key")),
          );
        }
        assert.equal(
          (await fetch(profileInfo.origin + "/api/auth/me")).status,
          403,
        );
        assert.equal(
          (
            await fetch(
              "http://127.0.0.1:" + profileInfo.port + "/api/v1/health/live",
            )
          ).status,
          403,
        );

        if (launch === 0) {
          fileId = await page.evaluate(async () => {
            const body = new FormData();
            body.append(
              "file",
              new File(["only local preview"], "fixture.txt", {
                type: "text/plain",
              }),
            );
            const r = await fetch("/api/files/upload", {
              method: "POST",
              body,
            });
            if (!r.ok) throw Error("Upload failed " + r.status);
            return (await r.json()).id;
          });
        }
        if (launch === 0) approved = await approveWorkbook(page);
        const room = await page.evaluate(async () => {
          const list = await (await fetch("/api/conversations")).json();
          const saved = list.items.find((item) => item.title === "문서 작업");
          if (!saved)
            throw Error("Saved room is missing from the owner's chat list");
          const detail = await (
            await fetch("/api/conversations/" + saved.id)
          ).json();
          return { id: detail.id, title: detail.title, owner: detail.user_id };
        });
        if (launch === 0) roomId = room.id;
        assert.ok(roomId);
        assert.deepEqual(room, {
          id: roomId,
          title: "문서 작업",
          owner: userId,
        });
        const workbook = await page.evaluate(async (url) => {
          const response = await fetch(url);
          const bytes = new Uint8Array(await response.arrayBuffer());
          return response.ok && bytes[0] === 0x50 && bytes[1] === 0x4b;
        }, approved);
        assert.ok(workbook);
        const opened = app.waitForEvent("window", { timeout: 20000 });
        await page.evaluate((id) => {
          window.open("/api/files/" + id, "_blank");
        }, fileId);
        const preview = await opened;
        await preview.getByText("only local preview").first().waitFor();
        assert.equal(await preview.evaluate(() => typeof window.agentKitDesktop), "undefined");
        const blocked = await preview.evaluate(async () => {
          try {
            await fetch("/api/auth/me");
            return false;
          } catch {
            return true;
          }
        });
        assert.ok(blocked);
        await preview.close();
        if (launch === 0) {
          reminderId = await setReminder(page, roomId);
          assert.ok(reminderId);
          await checkMemoryRelease(app, page, profileInfo, approved);
        }
      } finally {
        await app.close();
      }
    }
  },
);
