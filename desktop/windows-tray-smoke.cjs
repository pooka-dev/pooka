const assert = require("node:assert/strict");
const fs = require("node:fs");
const net = require("node:net");
const os = require("node:os");
const path = require("node:path");
const { DatabaseSync } = require("node:sqlite");
const { setTimeout: delay } = require("node:timers/promises");
const { capture, writeJson } = require("./collect-windows-memory.cjs");
const { packagedExecutable } = require("./packaged-executable.cjs");

const roomTitle = "트레이 예약 검증";
const checklistTitle = "합성 트레이 체크리스트";
const items = ["합성 자료 확인", "합성 마감 확인"];
const checklistContent = checklistTitle + "\n\n" + items.map((item) => "• " + item).join("\n");
const intervalMinutes = 2;
const recurrenceMs = intervalMinutes * 60_000;

function readPosts(db, roomId, ruleId) {
  const row = db.prepare(`
    SELECT
      (SELECT json_group_array(occurrence) FROM
        (SELECT occurrence FROM monitor_runs
         WHERE rule_id = ? AND status = 'CHECKLIST_POSTED'
         ORDER BY occurrence)) AS occurrences,
      count(*) AS messages,
      count(CASE WHEN content = ? THEN 1 END) AS checklists
    FROM messages WHERE conversation_id = ? AND role = 'assistant' AND model_name = 'local-schedule'
  `).get(ruleId.replaceAll("-", ""), checklistContent, roomId.replaceAll("-", ""));
  return {
    occurrences: JSON.parse(row.occurrences).map(Date.parse),
    messages: row.messages,
    checklists: row.checklists,
  };
}

function verifyPosts({ occurrences, messages, checklists }, expected) {
  assert.deepEqual(occurrences, expected, "The rule should publish once for each expected occurrence");
  assert.equal(messages, expected.length, "The same room should contain one post per occurrence");
  assert.equal(checklists, expected.length, "Each post should contain the expected checklist");
}

async function waitFor(check, description, timeout = 10_000) {
  const deadline = performance.now() + timeout;
  while (performance.now() < deadline) {
    const result = await check();
    if (result) return result;
    await delay(250);
  }
  throw Error(description);
}

function portClosed(port) {
  return new Promise((resolve, reject) => {
    const socket = net.createConnection({ host: "127.0.0.1", port, timeout: 1000 });
    socket.once("connect", () => { socket.destroy(); resolve(false); });
    socket.once("timeout", () => { socket.destroy(); resolve(false); });
    socket.once("error", (error) => {
      if (error.code === "ECONNREFUSED") resolve(true);
      else reject(error);
    });
  });
}

function request(page, url, method = "GET", body) {
  return page.evaluate(async (input) => {
    const response = await fetch(input.url, {
      method: input.method,
      headers: input.body ? { "Content-Type": "application/json" } : {},
      body: JSON.stringify(input.body),
      signal: AbortSignal.timeout(10_000),
    });
    if (!response.ok) throw Error("Workspace request returned " + response.status);
    return response.json();
  }, { url, method, body });
}

async function useTray(app, itemId) {
  await app.evaluate(async ({ BrowserWindow, dialog }, id) => {
    const item = globalThis.traySmokeMenu?.getMenuItemById(id);
    if (!item) throw Error("Tray action is missing");
    const original = dialog.showMessageBox;
    if (id === "unload-workspace")
      dialog.showMessageBox = async () => ({ response: 1, checkboxChecked: false });
    try {
      await item.click(item, BrowserWindow.getFocusedWindow(), {});
    } finally {
      dialog.showMessageBox = original;
    }
  }, itemId);
}

async function main(output, executablePath) {
  assert.equal(process.platform, "win32", "This smoke requires an installed Windows app and CIM");
  assert.ok(output && executablePath, "Supply an evidence directory and installed pooka.exe");
  const sampleSeconds = Number(process.env.POOKA_WINDOWS_TRAY_SAMPLE_SECONDS ?? 10);
  assert.ok(Number.isFinite(sampleSeconds) && sampleSeconds >= 1 && sampleSeconds <= 30,
    "POOKA_WINDOWS_TRAY_SAMPLE_SECONDS must be between 1 and 30");
  const frontend = { paths: [path.resolve(__dirname, "../frontend")] };
  const { _electron } = require(require.resolve("playwright", frontend));
  const { expect } = require(require.resolve("@playwright/test", frontend));
  const checks = {
    run: {
      installedSmokePassed: process.env.POOKA_INSTALLED_SMOKE_OUTCOME === "success",
      traySmokePassed: false,
      appExited: false,
      temporaryProfileRemoved: false,
    },
  };
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "pooka-tray-smoke-"));
  const env = { ...process.env, DEBUG: "false", NEXT_TELEMETRY_DISABLED: "1" };
  delete env.ELECTRON_RUN_AS_NODE;
  delete env.POOKA_SMOKE_DEMO;
  let app, db;
  const ports = new Set();
  let stage = "launch";

  async function workspacePort(page) {
    // A reopened window keeps the selected room in ?id=.
    await page.waitForURL(/\/chat\/?(\?.*)?$/, { timeout: 30_000 });
    const port = Number(new URL(page.url()).port);
    ports.add(port);
    return port;
  }

  async function openRoom(page) {
    const port = await workspacePort(page);
    const cookies = page.getByRole("button", { name: "선택 쿠키 거부" });
    if (await cookies.isVisible()) await cookies.click();
    const room = page.getByRole("button", { name: roomTitle, exact: true });
    // A new profile opens the setup guide beside the chat once; close it so the room list keeps its place.
    const closeGuide = page.getByRole("button", { name: "시작 가이드 닫기", exact: true });
    await room.or(closeGuide).first().waitFor({ timeout: 20_000 });
    if (await closeGuide.isVisible()) await closeGuide.click();
    await room.click({ timeout: 20_000 });
    return port;
  }

  try {
    fs.writeFileSync(path.join(profile, "workspace-view.json"), JSON.stringify({ locale: "ko" }));
    app = await _electron.launch({
      executablePath: packagedExecutable(executablePath),
      args: ["--user-data-dir=" + profile],
      env,
      timeout: 60_000,
    });
    const runtime = await app.evaluate(({ app, Tray }) => {
      const original = Tray.prototype.setContextMenu;
      Tray.prototype.setContextMenu = function (menu) {
        globalThis.traySmokeMenu = menu;
        return original.call(this, menu);
      };
      return { packaged: app.isPackaged, profile: app.getPath("userData") };
    });
    assert.equal(runtime.packaged, true);
    assert.equal(fs.realpathSync(runtime.profile), fs.realpathSync(profile));
    let page = await app.firstWindow({ timeout: 60_000 });
    await workspacePort(page);
    const apiPort = await page.evaluate(() => window.agentKitDesktop.apiPort);
    ports.add(apiPort);

    stage = "register_checklist";
    const room = await request(page, "/api/conversations", "POST", { title: roomTitle });
    await page.reload();
    const webPort = await openRoom(page);
    const prefix = "/api/workbench/conversations/" + room.id + "/monitors";
    const proposal = await request(page, prefix + "/proposals", "POST", {
      name: checklistTitle,
      url: "",
      interval_minutes: intervalMinutes,
      task: { kind: "checklist", instruction: checklistTitle, items },
    });
    const rule = await request(page, prefix + "/proposals/" + proposal.id + "/confirm", "POST");
    const firstDue = Date.parse(rule.next_due);
    assert.ok(firstDue > Date.now());
    db = new DatabaseSync(path.join(profile, "media", "pooka.sqlite3"), { readOnly: true, timeout: 1500 });
    const read = () => readPosts(db, room.id, rule.id);
    verifyPosts(read(), []);

    for (const [index, scenario] of ["tray-hidden", "workspace-unloaded"].entries()) {
      stage = scenario;
      const entry = checks[scenario] = {};
      const unloaded = index === 1;
      const expected = Array.from({ length: index + 1 }, (_, i) => firstDue + i * recurrenceMs);
      const due = expected.at(-1);
      const verifyAndRecord = (snapshot) => {
        entry.occurrencesPosted = snapshot.occurrences.length - index;
        entry.duplicatePosts = Math.max(0, snapshot.messages - expected.length);
        verifyPosts(snapshot, expected);
      };
      if (unloaded) {
        await useTray(app, "unload-workspace");
        await waitFor(() => page.isClosed(), "The workspace window should be released");
        await waitFor(() => portClosed(webPort), "The workspace loopback port should close");
        entry.workspaceReleased = true;
      } else {
        await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].close());
        entry.windowHidden = await app.evaluate(({ BrowserWindow }) => {
          const windows = BrowserWindow.getAllWindows();
          return windows.length === 1 && !windows[0].isVisible();
        });
        entry.workspaceServiceAlive = (await request(page, "/api/auth/me")).id !== undefined;
        assert.ok(entry.windowHidden && entry.workspaceServiceAlive);
      }
      assert.ok(Date.now() < due, "The tray state must be active before the scheduled occurrence");
      entry.pythonServiceAlive = (await fetch(
        "http://127.0.0.1:" + apiPort + "/api/v1/health/live",
        { signal: AbortSignal.timeout(2000) },
      )).status === 403;
      assert.ok(entry.pythonServiceAlive);

      const sampled = await capture({
        output, scenario, pid: app.process().pid, seconds: sampleSeconds, interval: 1,
      });
      assert.ok(sampled.stopReason === "duration", "CIM sampling stopped: " + sampled.stopReason);
      assert.ok(Date.parse(sampled.startedUtc) + sampled.elapsedMs < due,
        "The idle sampling window should end before the checklist runs");
      const posted = await waitFor(() => {
        const snapshot = read();
        return snapshot.occurrences.length >= expected.length && snapshot;
      }, "The scheduler did not post in the tray state", due + 30_000 - Date.now());
      verifyAndRecord(posted);

      const reopened = unloaded ? app.waitForEvent("window", { timeout: 30_000 }) : page;
      await useTray(app, "open-chat");
      page = await reopened;
      if (unloaded) {
        await workspacePort(page);
        const disabled = await request(page, prefix + "/" + rule.id, "PATCH", { enabled: false });
        assert.equal(disabled.enabled, false, "The checklist rule should stop after the second occurrence");
        assert.ok(Date.now() < due + recurrenceMs, "The rule should stop before the third occurrence");
      }
      await openRoom(page);
      const visible = page.getByRole("region", { name: "채팅 메시지" })
        .getByText(checklistTitle, { exact: true });
      await expect(visible).toHaveCount(expected.length, { timeout: 20_000 });
      assert.equal((await request(page, "/api/conversations/" + room.id)).id, room.id);
      entry.sameProfile = await page.evaluate(() => window.agentKitDesktop.apiPort) === apiPort;
      assert.ok(entry.sameProfile);
      verifyAndRecord(read());
    }
    checks.run.traySmokePassed = true;
  } catch (error) {
    checks.run.failureStage = stage;
    throw error;
  } finally {
    try {
      db?.close();
      if (app) {
        // Playwright no longer resolves the Electron process after close.
        const child = app.process();
        await app.close();
        await Promise.all(Array.from(ports, (port) =>
          waitFor(() => portClosed(port), "A desktop loopback port remained open"),
        ));
        checks.run.appExited = child.exitCode !== null || child.signalCode !== null;
        assert.ok(checks.run.appExited, "The installed app should exit");
      }
    } finally {
      try {
        fs.rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
        checks.run.temporaryProfileRemoved = !fs.existsSync(profile);
        assert.ok(checks.run.temporaryProfileRemoved);
      } finally {
        writeJson(output, "checks.json", checks);
      }
    }
  }
}

if (require.main === module)
  main(process.argv[2], process.argv[3]).catch((error) => {
    console.error(error.message);
    process.exitCode = 1;
  });

module.exports = { checklistContent, readPosts, verifyPosts };
