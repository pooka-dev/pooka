// Exercise the shipped app with disposable local profiles and synthetic documents.
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const fs = require("node:fs");
const { createConnection } = require("node:net");
const os = require("node:os");
const path = require("node:path");
const { DatabaseSync, backup } = require("node:sqlite");
const test = require("node:test");
const { setTimeout: delay } = require("node:timers/promises");
const { _electron } = require(
  require.resolve("playwright", {
    paths: [path.resolve(__dirname, "../frontend")],
  }),
);
const fixtures = path.resolve(__dirname, "../backend/tests/fixtures/documents");
const demoPrompt = "Show the local demo report.";

function packagedExecutable() {
  const override =
    process.env.POOKA_SMOKE_EXECUTABLE ??
    process.env.AGENT_KIT_SMOKE_EXECUTABLE;
  if (override) return path.resolve(override);
  const out = path.join(__dirname, "dist");
  if (process.platform === "win32")
    return path.join(out, "win-unpacked", "pooka.exe");
  const mac = process.arch === "arm64" ? "mac-arm64" : "mac";
  return path.join(out, mac, "pooka.app", "Contents", "MacOS", "pooka");
}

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
  } finally {
    old.close();
  }
}

async function approveWorkbook(page) {
  const cookies = page.getByRole("button", { name: "Reject optional" });
  if (await cookies.isVisible()) await cookies.click();
  await page.getByRole("button", { name: "문서 작업 열기", exact: true }).click();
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
  const [approval] = await Promise.all([
    page.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        /^\/api\/workbench\/conversations\/[^/]+\/documents\/runs\/[^/]+\/approve$/.test(
          new URL(response.url()).pathname,
        ),
    ),
    page.getByRole("button", { name: "검토한 초안 확정" }).click(),
  ]);
  assert.equal(approval.status(), 200, "workbook approval should return HTTP 200");
  const approved = await approval.json();
  assert.equal(approved.status, "APPROVED");
  assert.equal(approved.is_current, true);
  const card = page.getByRole("heading", { name: "현재 확정본" }).locator("..");
  const url = await card
    .getByRole("link", { name: "다운로드" })
    .getAttribute("href");
  assert.ok(url);
  return url;
}

// Route the real Electron download to the temporary test directory instead of the user's Downloads folder.
async function download(app, page, link, destination) {
  await app.evaluate(
    ({ BrowserWindow }, { origin, destination }) => {
      const { session } = BrowserWindow.getAllWindows().find((window) =>
        window.webContents.getURL().startsWith(origin + "/"),
      ).webContents;
      globalThis.smokeDownload = new Promise((resolve) => {
        const timer = setTimeout(() => {
          session.removeListener("will-download", receive);
          resolve("timed out");
        }, 15000);
        function receive(_event, item) {
          item.setSavePath(destination);
          item.once("done", (_event, state) => {
            clearTimeout(timer);
            resolve(state);
          });
        }
        session.once("will-download", receive);
      });
    },
    { origin: new URL(page.url()).origin, destination },
  );
  await link.click();
  assert.equal(
    await app.evaluate(() => globalThis.smokeDownload),
    "completed",
    `download should save ${path.basename(destination)}`,
  );
  return fs.readFileSync(destination);
}

function demoErrorKind(text) {
  const code = text.match(
    /\b(?:WinError|Errno) \d{1,6}\b|^\[exit code -?\d{1,12}\]/,
  );
  if (code) return code[0];
  if (/officecli timed out/i.test(text)) return "OfficeCLI timeout";
  if (/needs the document tools|document tools are unavailable/i.test(text))
    return "document tools unavailable";
  if (/not in the workspace/i.test(text))
    return "document absent from workspace";
  if (/^Refused:/i.test(text)) return "OfficeCLI argument rejected";
  return null;
}

function watchDemoEvents(context) {
  const events = [];
  const report = (event) => {
    if (events.length < 48) events.push(event);
  };
  const parse = ({ payload }) => {
    if (payload.length > 65536) return null;
    try {
      return JSON.parse(payload.toString());
    } catch {
      return null;
    }
  };
  const watchPage = (page) =>
    page.on("websocket", (socket) => {
      if (new URL(socket.url()).pathname !== "/api/v1/ws/agent") return;
      report("socket created");
      socket.on("socketerror", () => report("socket error"));
      socket.on("close", () => report("socket closed"));
      socket.on("framesent", (frame) => {
        if (parse(frame)?.message === demoPrompt) report("demo prompt sent");
      });
      socket.on("framereceived", (frame) => {
        const event = parse(frame);
        switch (event?.type) {
          case "user_prompt_processed":
          case "final_result":
          case "complete":
            report(event.type);
            break;
          case "error":
            report(
              "error: " +
                (demoErrorKind(String(event.data?.message ?? "")) ??
                  "unclassified"),
            );
            break;
          case "tool_call": {
            const name = event.data?.tool_name;
            const command = event.data?.args?.args?.[0];
            if (
              name === "office" &&
              ["create", "batch", "view"].includes(command)
            ) {
              report("tool call: office " + command);
            } else if (["office", "show_document", "show_ui"].includes(name)) {
              report("tool call: " + name);
            }
            break;
          }
          case "tool_result": {
            const output = String(event.data?.content ?? "");
            report(
              "tool result: " +
                (demoErrorKind(output) ??
                  (output.includes('"a2ui":') ? "A2UI" : "returned")),
            );
            break;
          }
        }
      });
    });
  context.on("page", watchPage);
  context.pages().forEach(watchPage);
  return events;
}

async function logDemoFailure(t, page, profile, events) {
  try {
    const workspaces = path.join(profile, "media", "workspaces");
    const hasReport =
      fs.existsSync(workspaces) &&
      fs
        .readdirSync(workspaces, { withFileTypes: true })
        .some(
          (entry) =>
            entry.isDirectory() &&
            fs.existsSync(path.join(workspaces, entry.name, "report.docx")),
        );
    const messages = await page
      .getByText(/❌ Error:|needs the document tools/)
      .filter({ visible: true })
      .allTextContents();
    const visibleErrors = messages
      .slice(0, 3)
      .map((text) => demoErrorKind(text) ?? "unclassified");
    // Print only known event names, classified failures and a file-presence flag.
    t.diagnostic(
      "Windows DOCX diagnostics: " +
        JSON.stringify({ events, hasReport, visibleErrors }),
    );
  } catch {
    t.diagnostic("Windows DOCX diagnostics were unavailable");
  }
}

async function checkDemoChat(app, page, root, onDemoFailure) {
  await page
    .getByRole("dialog", { name: "방 작업" })
    .getByRole("button", { name: "Close", exact: true })
    .click();
  await page.getByRole("button", { name: /^new chat$/i }).click();
  const notice = path.join(fixtures, "notice.hwp");
  const [upload] = await Promise.all([
    page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === "/api/files/upload" &&
        response.request().method() === "POST",
    ),
    page.locator('input[type="file"][accept*=".hwp"]').setInputFiles(notice),
  ]);
  assert.equal(
    upload.status(),
    201,
    "chat attachment should upload the HWP original",
  );
  assert.equal((await upload.json()).file_type, "hwp");
  await page.getByText("notice.hwp", { exact: true }).waitFor();

  // The demo model generates a scripted report. HWP extraction is checked separately in approveWorkbook.
  const card = page
    .getByTestId("office-document")
    .filter({ hasText: "report.docx" });
  try {
    await page.getByPlaceholder("Type a message...").fill(demoPrompt);
    await page.getByRole("button", { name: "Send message" }).click();
    await card.waitFor({ timeout: 60000 });
  } catch (error) {
    await onDemoFailure?.();
    throw error;
  }
  await card.scrollIntoViewIfNeeded();
  await card
    .frameLocator('iframe[title="Preview of report.docx"]')
    .getByText("Highlights", { exact: true })
    .waitFor({ timeout: 30000 });
  const report = await download(
    app,
    page,
    card.getByRole("link", { name: "Download" }),
    path.join(root, "report.docx"),
  );
  assert.equal(report.subarray(0, 2).toString(), "PK");
  assert.ok(
    report.includes("word/document.xml"),
    "download should contain an OOXML Word document",
  );

  await page.getByRole("button", { name: /notice\.hwp/ }).click();
  const attachment = page.getByRole("complementary", { name: "File preview" });
  const original = await download(
    app,
    page,
    attachment.getByTitle("Download", { exact: true }),
    path.join(root, "notice.hwp"),
  );
  assert.deepEqual(original, fs.readFileSync(notice));
  await attachment.getByRole("button", { name: "Close preview" }).click();
}

async function waitUntil(predicate, description) {
  const deadline = Date.now() + 8000;
  while (Date.now() < deadline) {
    if (await predicate()) return;
    await delay(100);
  }
  assert.fail(description);
}

function waitForClosedPort(port) {
  return waitUntil(
    () => new Promise((resolve, reject) => {
      const socket = createConnection({ host: "127.0.0.1", port });
      socket.once("connect", () => {
        socket.destroy();
        resolve(false);
      });
      socket.once("error", (error) => {
        if (error.code === "ECONNREFUSED") resolve(true);
        else reject(error);
      });
      socket.setTimeout(500, () => {
        socket.destroy();
        resolve(false);
      });
    }),
    `loopback port ${port} should close`,
  );
}

function macRuntimePids(app) {
  if (process.platform !== "darwin") return [];
  const entries = execFileSync("ps", ["-ww", "-axo", "pid=,ppid=,args="], {
    encoding: "utf8",
  });
  const parent = app.process().pid;
  const pids = [];
  for (const line of entries.split("\n")) {
    const entry = /^\s*(\d+)\s+(\d+)\s+.*\/(?:sidecar\.py|web\.cjs)$/.exec(line);
    if (entry && Number(entry[2]) === parent) pids.push(Number(entry[1]));
  }
  assert.equal(pids.length, 2, "expected the FastAPI and Next.js child processes");
  return pids;
}

function waitForExit(pid) {
  return waitUntil(() => {
    try {
      process.kill(pid, 0);
      return false;
    } catch (error) {
      if (error.code === "ESRCH") return true;
      throw error;
    }
  }, `runtime child ${pid} should exit`);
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
  await waitForClosedPort(Number(new URL(profileInfo.origin).port));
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
  assert.deepEqual(result, {
    file: true,
    api: profileInfo.port,
    name: "내 작업 공간",
  });
  return Number(new URL(restored.url()).port);
}

test(
  "installed demo chat, document review, session boundary and restart",
  { timeout: 240000 },
  async (t) => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "pooka-smoke-"));
    t.after(() =>
      fs.rmSync(root, { recursive: true, force: true, maxRetries: 3 }),
    );
    const env = { ...process.env, DEBUG: "false", AI_MODEL: "demo" };
    delete env.ELECTRON_RUN_AS_NODE;
    const source =
      (process.env.POOKA_SMOKE_SOURCE ?? process.env.AGENT_KIT_SMOKE_SOURCE) ===
      "1";
    const executablePath = source ? require("electron") : packagedExecutable();
    const fresh = path.join(root, "pooka");
    const previous = path.join(root, "Agent Kit");
    let fileId, approved, userId, roomId;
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
      const ports = new Set();
      const children = new Set();
      let failed = false;
      try {
        const demoEvents =
          process.platform === "win32" && launch === 0
            ? watchDemoEvents(app.context())
            : null;
        if (launch === 0) await captureTray(app);
        const running = await app.evaluate(({ app }) => ({
          name: app.getName(),
          data: app.getPath("userData"),
        }));
        assert.equal(running.name, "pooka");
        assert.equal(fs.realpathSync(running.data), fs.realpathSync(profile));
        const page = await app.firstWindow({ timeout: 60000 });
        await page.waitForURL(/\/chat\/?$/, { timeout: 60000 });
        await page.getByRole("button", { name: "방 작업" }).first().waitFor();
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
        ports.add(profileInfo.port);
        ports.add(Number(new URL(profileInfo.origin).port));
        for (const pid of macRuntimePids(app)) children.add(pid);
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
        if (launch === 0) {
          approved = await approveWorkbook(page);
          await checkDemoChat(
            app,
            page,
            root,
            demoEvents
              ? () => logDemoFailure(t, page, profile, demoEvents)
              : undefined,
          );
        }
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
          ports.add(await checkMemoryRelease(app, page, profileInfo, approved));
          for (const pid of macRuntimePids(app)) children.add(pid);
        }
      } catch (error) {
        failed = true;
        throw error;
      } finally {
        const close = await Promise.allSettled([app.close()]);
        const shutdown = await Promise.allSettled([
          ...Array.from(ports, waitForClosedPort),
          ...Array.from(children, waitForExit),
        ]);
        const errors = [...close, ...shutdown].flatMap((result) =>
          result.status === "rejected" ? [result.reason] : [],
        );
        if (errors.length) {
          if (!failed) throw new AggregateError(errors, "Desktop smoke cleanup failed");
          for (const error of errors) t.diagnostic(`Cleanup after smoke failure: ${error}`);
        }
      }
    }
  },
);
