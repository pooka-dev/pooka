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
const { verifyBundledSkills } = require("./bundled-skills.cjs");
const resolveVeilkitPin = require("./veilkit-pin.cjs");
const { _electron } = require(
  require.resolve("playwright", {
    paths: [path.resolve(__dirname, "../frontend")],
  }),
);
const fixtures = path.resolve(__dirname, "../backend/tests/fixtures/documents");
const demoPrompt = "Show the local demo report.";
const offlineScheduleNames = ["설치본 예약", "설치본 묶음 예약 1", "설치본 묶음 예약 2"];
const unloadedScheduleName = "화면 해제 예약";

const { packagedExecutable } = require("./packaged-executable.cjs");
const { defaults } = require("./workspace-view-options.json");
const workspaceView = {
  ...defaults,
  locale: "ko",
  density: 28,
  roomWidth: 287,
  readingWidth: 735,
  theme: "dark",
  darkTheme: "nord",
  uiScale: 110,
  uiFont: "Courier New",
  baseSize: 16,
  chatLineHeight: 160,
};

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
    const setDue = old.prepare("UPDATE monitor_rules SET next_due = ? WHERE name = ?");
    const due = sqliteDate(Date.now() - 60_000);
    for (const name of offlineScheduleNames) assert.equal(setDue.run(due, name).changes, 1);
  } finally {
    old.close();
  }
}

function sqliteDate(timestamp) {
  return new Date(timestamp).toISOString().slice(0, -1).replace("T", " ") + "000";
}

async function setReminder(page, roomId, name) {
  return await page.evaluate(async ({ room, name }) => {
    const path = "/api/workbench/conversations/" + room + "/monitors/proposals";
    const response = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name,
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
  }, { room: roomId, name });
}

async function expectMissedAndStart(page, roomId, ruleIds) {
  const review = page.getByRole("complementary", { name: "놓친 예약", exact: true });
  for (const name of offlineScheduleNames) {
    await review.getByRole("heading", { name, exact: true }).waitFor({ timeout: 30000 });
  }
  await page.getByRole("textbox", { name: "CLI 입력" }).waitFor();
  const runsPath = "/api/workbench/conversations/" + roomId + "/monitors/";
  const count = async (ruleId) =>
    page.evaluate(async (url) => {
      const response = await fetch(url);
      if (!response.ok) throw Error("Schedule results refused: " + response.status);
      return (await response.json()).filter((run) => run.status === "REMINDER_POSTED").length;
    }, runsPath + ruleId + "/history");
  assert.deepEqual(await Promise.all(ruleIds.map(count)), [0, 0, 0]);
  await review.getByText("첫 미실행 시각", { exact: false }).first().waitFor();
  const first = review.getByRole("listitem").filter({ hasText: offlineScheduleNames[0] });
  const singleSize = (await first.getByRole("button", { name: "지금 한 번 실행" }).boundingBox()).height;
  const batchSize = (await review.getByRole("button", { name: "모두 순차 실행" }).boundingBox()).height;
  assert.ok(singleSize < batchSize, "row actions should be smaller than the batch controls");
  await first.getByRole("button", { name: "지금 한 번 실행" }).click();
  await first.waitFor({ state: "hidden" });
  await review.getByRole("button", { name: "모두 순차 실행" }).waitFor();
  await review.getByRole("button", { name: "모두 동시 실행" }).click();
  await review.waitFor({ state: "hidden" });
  await page.getByRole("button", { name: "채팅방 열기", exact: true }).click();
  await page.getByRole("heading", { name: "문서 작업", exact: true }).waitFor();
  for (let attempt = 0; attempt < 40; ++attempt) {
    if ((await Promise.all(ruleIds.map(count))).every((value) => value === 1)) break;
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  assert.deepEqual(await Promise.all(ruleIds.map(count)), [1, 1, 1]);
  await page.getByRole("button", { name: "예약", exact: true }).click();
  const workbench = page.getByRole("region", { name: "예약 작업" });
  const rule = workbench.locator("section").filter({
    has: page.getByRole("heading", { name: offlineScheduleNames[0], exact: true }),
  });
  await rule.getByRole("button", { name: "실행 기록", exact: true }).click();
  await rule.getByText("설치본 확인이 필요합니다.", { exact: true }).waitFor();
  await page.keyboard.press("Escape");
  await workbench.waitFor({ state: "hidden" });
}

async function approveWorkbook(app, page, root) {
  const cookies = page.getByRole("button", { name: "선택 쿠키 거부" });
  if (await cookies.isVisible()) await cookies.click();
  await page.getByRole("button", { name: "문서 작업 열기", exact: true }).click();
  await page.getByRole("button", { name: "작업용 채팅방 만들기" }).click();
  const documentPane = page.getByRole("complementary", { name: "문서 작업", exact: true });
  await documentPane.waitFor();
  assert.ok(await documentPane.evaluate((panel) => !!panel.closest("[data-workspace-grid]")));
  await page.getByRole("textbox", { name: "CLI 입력" }).fill("문서 작업 중 작성한 초안");
  await page
    .getByLabel("기준 통합문서 업로드")
    .setInputFiles(path.join(fixtures, "master.xlsx"));
  await page.getByRole("button", { name: "근거 선택 계속", exact: true }).click();
  await page
    .getByLabel("근거 자료 업로드")
    .setInputFiles(path.join(fixtures, "notice.hwp"));
  await page.getByRole("button", { name: "보호 확인 계속", exact: true }).click();
  await page.getByRole("button", { name: "변경할 셀 선택", exact: true }).click();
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
  const [draft] = await Promise.all([
    page.waitForResponse((response) => response.request().method() === "POST" && response.url().endsWith("/propose")),
    page.getByRole("button", { name: "로컬 초안 생성" }).click(),
  ]);
  if (!draft.ok()) assert.fail(`Workbook draft returned HTTP ${draft.status()}: ${await draft.text()}`);
  // The chat's status widget offers the same action once the draft waits for review.
  await documentPane.getByRole("button", { name: "변경안 검토" }).waitFor();
  const listState = await page.evaluate(async () => (await fetch("/api/conversations?include_workspace_status=true")).json());
  assert.ok(listState.attention_count > 0);
  assert.ok(listState.items.some((room) => room.activity?.attention === "document" && room.activity.changed_cells === 1));
  await documentPane.getByRole("button", { name: "변경안 검토" }).click();
  const changeDialog = documentPane.getByRole("region", { name: "변경 선택" });
  await changeDialog.waitFor();
  assert.equal(await page.getByRole("textbox", { name: "CLI 입력" }).inputValue(), "문서 작업 중 작성한 초안");
  assert.equal(await page.getByRole("dialog").count(), 0);
  const [approval] = await Promise.all([
    page.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        /^\/api\/workbench\/conversations\/[^/]+\/documents\/runs\/[^/]+\/approve$/.test(
          new URL(response.url()).pathname,
        ),
    ),
    changeDialog.getByRole("button", { name: "확인", exact: true }).click(),
  ]);
  assert.equal(approval.status(), 200, "workbook approval should return HTTP 200");
  const approved = await approval.json();
  assert.equal(approved.status, "APPROVED");
  assert.equal(approved.is_current, true);
  const url = new URL(approval.url()).pathname.replace(/\/approve$/, "/approved-file");
  const destination = path.join(await fs.promises.realpath(root), "승인본-사본.xlsx");
  const steps = documentPane.getByRole("navigation", { name: "문서 작업 단계" });
  await page.getByRole("button", { name: "새 변경안 준비", exact: true }).click();
  await steps.getByRole("button", { name: "변경안", exact: true }).click();
  await page.getByRole("button", { name: "근거와 기준값 확인" }).click();
  await page.getByRole("checkbox", { name: /15000/ }).first().check();
  await page.getByText("변경 값 직접 입력", { exact: true }).click();
  await page.getByLabel("자료형").selectOption("number");
  await page.getByLabel("새 값").fill("16000");
  const [draftResponse] = await Promise.all([
    page.waitForResponse((response) => response.request().method() === "POST" && response.url().endsWith("/propose")),
    page.getByRole("button", { name: "로컬 초안 생성" }).click(),
  ]);
  assert.equal(draftResponse.status(), 200);
  const nextDraft = await draftResponse.json();
  const nextApproval = new URL(draftResponse.url()).pathname.replace(/\/propose$/, "/approve");

  // A newer draft takes the chat's document widget, so the approved copy opens from the confirm step.
  await steps.getByRole("button", { name: "확정", exact: true }).click();
  await documentPane.getByRole("button", { name: "확정본 보기", exact: true }).click();
  await app.evaluate(({ dialog }) => {
    const original = dialog.showSaveDialog;
    globalThis.smokeApprovedDialog = new Promise((opened) => {
      dialog.showSaveDialog = async (_parent, options) => {
        dialog.showSaveDialog = original;
        opened(options);
        return new Promise((complete) => { globalThis.smokeCompleteApprovedDialog = complete; });
      };
    });
  });
  await page.getByRole("button", { name: "사본 저장", exact: true }).click();
  const options = await app.evaluate(() => globalThis.smokeApprovedDialog);
  assert.ok(options.title.includes(approved.id.slice(0, 8)));
  assert.ok(options.defaultPath.endsWith("-" + approved.id.slice(0, 8) + ".xlsx"));

  try {
    const response = await app.evaluate(async ({ BrowserWindow }, { origin, approve, base }) => {
      const primary = BrowserWindow.getAllWindows().find((view) => view.webContents.getURL().startsWith(origin));
      const other = new BrowserWindow({ show: false, webPreferences: { session: primary.webContents.session, sandbox: true } });
      try {
        await other.loadURL(origin + "/chat");
        return await other.webContents.executeJavaScript(
          "(async () => { const response = await fetch(" + JSON.stringify(approve) +
          ", { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: " +
          JSON.stringify(JSON.stringify({ base_version_id: base, confirm_unverified: true })) +
          " }); return { status: response.status, body: await response.json() }; })()"
        );
      } finally {
        other.destroy();
      }
    }, { origin: new URL(approval.url()).origin, approve: nextApproval, base: nextDraft.base_version_id });
    assert.equal(response.status, 200);
    assert.equal(response.body.id, nextDraft.id);
    assert.equal(response.body.is_current, true);
  } finally {
    await app.evaluate((_, target) => {
      globalThis.smokeCompleteApprovedDialog({ canceled: false, filePath: target });
    }, destination);
  }
  const exported = page.getByRole("status").filter({ hasText: "저장 위치 ·" });
  try {
    await exported.waitFor({ timeout: 15000 });
  } catch (error) {
    throw new Error("Native export status: " + (await page.getByRole("alert").allTextContents()).join(" "), { cause: error });
  }
  const displayed = (await exported.innerText()).split("저장 위치 ·")[1].trim();
  assert.equal(await fs.promises.realpath(displayed), await fs.promises.realpath(destination));
  const bytes = await page.evaluate(async (url) => {
    const response = await fetch(url);
    return [...new Uint8Array(await response.arrayBuffer())];
  }, url);
  assert.deepEqual(fs.readFileSync(destination), Buffer.from(bytes));
  const newestBytes = await page.evaluate(async (target) => {
    const response = await fetch(target);
    if (!response.ok) throw Error("New approved copy unavailable: " + response.status);
    return [...new Uint8Array(await response.arrayBuffer())];
  }, nextApproval.replace(/\/approve$/, "/approved-file"));
  assert.notDeepEqual(Buffer.from(newestBytes), Buffer.from(bytes));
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
  await page.goto(new URL("/chat?demo=1", page.url()).href);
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
    await page.getByPlaceholder("메시지를 입력하세요…").fill(demoPrompt);
    await page.getByRole("button", { name: "메시지 보내기" }).click();
    await card.waitFor({ timeout: 60000 });
  } catch (error) {
    await onDemoFailure?.();
    throw error;
  }
  await card.scrollIntoViewIfNeeded();
  await card.click();
  const reportTitle = { name: "Q4 Business Review", exact: true };
  const artifact = page.getByRole("complementary", reportTitle)
    .or(page.getByRole("dialog", reportTitle));
  const iframe = artifact.locator('iframe[title="report.docx 미리보기"]');
  const preview = iframe.contentFrame();
  await preview.getByText("Highlights", { exact: true }).waitFor({ timeout: 30000 });
  await checkDemoLayout(app, page, artifact, iframe);
  const report = await download(
    app,
    page,
    artifact.getByRole("link", { name: "원본 다운로드" }),
    path.join(root, "report.docx"),
  );
  assert.equal(report.subarray(0, 2).toString(), "PK");
  assert.ok(
    report.includes("word/document.xml"),
    "download should contain an OOXML Word document",
  );

  await checkWorkspacePanels(app, page, artifact);
  await artifact.getByRole("button", { name: "미리보기 닫기" }).click();
  await page.getByRole("button", { name: "작업 파일", exact: true }).click();
  await page.getByRole("button", { name: "report.docx", exact: true }).click();
  await page.getByRole("complementary", { name: "report.docx", exact: true })
    .or(page.getByRole("dialog", { name: "report.docx", exact: true }))
    .frameLocator('iframe[title="report.docx 미리보기"]')
    .getByText("Highlights", { exact: true }).waitFor();

  await page.getByRole("button", { name: /notice\.hwp/ }).click();
  const attachmentName = { name: "notice.hwp", exact: true };
  const attachment = page
    .getByRole("complementary", attachmentName)
    .or(page.getByRole("dialog", attachmentName));
  const original = await download(
    app,
    page,
    attachment.getByRole("link", { name: "원본 다운로드", exact: true }),
    path.join(root, "notice.hwp"),
  );
  assert.deepEqual(original, fs.readFileSync(notice));
  await attachment.getByRole("button", { name: "미리보기 닫기", exact: true }).click();
  await attachment.waitFor({ state: "hidden" });
  await checkChatHistory(page);
}

async function checkChatHistory(page) {
  const rooms = page.locator("#workspace-conversations");
  const room = rooms.getByRole("button", { name: "문서 작업", exact: true });
  const schedule = page.getByRole("heading", { name: "예약 작업" });
  const heading = page.getByRole("region", { name: "에이전트 대화" }).getByRole("heading", { level: 1 });
  const back = page.getByRole("button", { name: "뒤로 가기", exact: true });
  const demoId = new URL(page.url()).searchParams.get("id");
  const atRoom = (id) => page.waitForURL((url) => url.searchParams.get("id") === id);

  assert.ok(demoId);
  assert.ok(await back.isDisabled(), "saving a new conversation should not add an empty history entry");
  await rooms.getByRole("button", { name: "예약", exact: true }).click();
  await schedule.waitFor();
  const roomFilter = page.getByRole("combobox", { name: "채팅방" });
  const otherId = await roomFilter.locator("option").filter({ hasText: "문서 작업" }).getAttribute("value");
  assert.ok(otherId && otherId !== demoId);
  await roomFilter.selectOption(otherId);
  await room.click();
  await atRoom(otherId);
  await heading.filter({ hasText: "문서 작업" }).waitFor();
  await back.click();
  await schedule.waitFor();
  assert.equal(await roomFilter.inputValue(), otherId);
  await page.keyboard.press("Escape");
  await atRoom(demoId);
  await heading.waitFor();
  await waitUntil(() => heading.evaluate((element) => element === document.activeElement),
    "going back from schedules should focus the restored room heading");
  assert.ok(await back.isDisabled());

  await room.click();
  await atRoom(otherId);
  let requestArrived;
  let releaseRequest;
  const arrived = new Promise((resolve) => { requestArrived = resolve; });
  const release = new Promise((resolve) => { releaseRequest = resolve; });
  const messages = `**/api/conversations/${demoId}/messages`;
  await page.route(messages, async (route) => {
    requestArrived();
    await release;
    await route.continue();
  }, { times: 1 });
  await back.click();
  await arrived;
  try {
    await rooms.getByRole("button", { name: "예약", exact: true }).click();
    await schedule.waitFor();
    const response = page.waitForResponse(messages);
    releaseRequest();
    assert.equal((await response).status(), 200);
    await back.click();
    await heading.filter({ hasText: "문서 작업" }).waitFor();
    await atRoom(otherId);
  } finally {
    releaseRequest();
  }
  await back.click();
  await atRoom(demoId);
  await waitUntil(() => back.isDisabled(), "the last Back should empty the chat history");

  await room.click();
  await atRoom(otherId);
  await page.route(messages, (route) => route.fulfill({ status: 404, json: { detail: "Not found" } }), { times: 1 });
  await back.click();
  await waitUntil(() => back.isDisabled(), "Back should remove a room that no longer exists");
  assert.equal(new URL(page.url()).searchParams.get("id"), otherId);

  await rooms.locator("[data-workspace-new-chat]").click();
  await heading.filter({ hasText: "새 대화" }).waitFor();
  await back.click();
  await atRoom(otherId);
  await heading.filter({ hasText: "문서 작업" }).waitFor();
}

async function checkWorkspacePanels(app, page, artifact) {
  const window = await app.browserWindow(page);
  const size = await window.evaluate((view) => view.getSize());
  const header = page.locator('[data-workspace-toolbar="chat"]');
  const filesButton = header.getByRole("button", { name: "작업 파일", exact: true });
  const files = page.locator("#workspace-files");
  const divider = (name) => page.getByRole("separator", { name, exact: true });
  const widths = () => page.evaluate(() => [
    "#workspace-conversations", '[aria-label="에이전트 대화"]',
    "#workspace-file-preview", "#workspace-files",
  ].map((selector) => Math.round(document.querySelector(selector).getBoundingClientRect().width)));
  const drag = async (separator, distance) => {
    const bounds = await separator.boundingBox();
    const x = bounds.x + bounds.width / 2;
    const y = bounds.y + bounds.height / 2;
    await page.mouse.move(x, y);
    await page.mouse.down();
    await page.mouse.move(x + distance, y, { steps: 6 });
    await page.mouse.up();
  };

  try {
    await window.evaluate((view) => view.setSize(1800, 920));
    await filesButton.click();
    await files.waitFor();
    const fileRow = files.getByRole("button", { name: "report.docx", exact: true });
    assert.equal(await fileRow.getAttribute("aria-current"), "true");
    const bars = await page.locator('[data-workspace-toolbar]').evaluateAll((headers) =>
      headers.filter((header) => header.getClientRects().length).map((header) => {
        const { y, height } = header.getBoundingClientRect();
        return [y, height];
      }),
    );
    assert.equal(bars.length, 4);
    assert.ok(bars.every(([y, height]) => y === bars[0][0] && height === bars[0][1]));
    if (process.platform === "darwin") {
      assert.deepEqual(await window.evaluate((view) => [
        view.getBounds().y, view.getContentBounds().y,
      ]).then(([windowY, contentY]) => contentY - windowY), 0);
      assert.equal(await page.locator("[data-native-titlebar]").count(), 1);
      assert.ok((await page.locator("#workspace-conversations [data-workspace-new-chat]").boundingBox()).x >= 80,
        "room controls should clear the macOS window buttons");
    }

    const rooms = divider("대화 목록 너비 조절");
    const viewer = divider("미리보기 너비 조절");
    const explorer = divider("작업 파일 너비 조절");
    const original = await widths();
    await drag(rooms, -22);
    await waitUntil(async () => (await widths())[0] < original[0], "dragging should narrow the room list");
    const roomChanged = await widths();
    assert.ok(roomChanged[0] < original[0] && roomChanged[1] > original[1]);
    assert.deepEqual(roomChanged.slice(2), original.slice(2));
    await viewer.focus();
    await viewer.press("ArrowLeft");
    await waitUntil(async () => (await widths())[2] > roomChanged[2], "the keyboard should widen the preview");
    const viewerChanged = await widths();
    assert.ok(viewerChanged[1] < roomChanged[1] && viewerChanged[2] > roomChanged[2]);
    assert.equal(viewerChanged[0], roomChanged[0]);
    assert.equal(viewerChanged[3], roomChanged[3]);
    await drag(explorer, -22);
    await waitUntil(async () => (await widths())[3] > viewerChanged[3], "dragging should widen the far-right file list");
    const filesChanged = await widths();
    assert.deepEqual(filesChanged.slice(0, 2), viewerChanged.slice(0, 2));
    assert.ok(filesChanged[2] < viewerChanged[2] && filesChanged[3] > viewerChanged[3]);
    const readView = () => page.evaluate(() => window.agentKitDesktop.getWorkspaceView());
    await waitUntil(async () => (await readView()).filesWidth !== workspaceView.filesWidth,
      "the renderer should persist the file-list width");
    const saved = await readView();
    for (const key of ["roomWidth", "previewWidth", "filesWidth"]) {
      assert.notEqual(saved[key], workspaceView[key]);
      workspaceView[key] = saved[key];
    }

    await window.evaluate((view) => view.setSize(1100, 750));
    await page.locator("[data-workspace-grid] #workspace-file-preview").waitFor();
    await page.locator("[data-workspace-grid] #workspace-files").waitFor();
    assert.ok((await page.getByPlaceholder("메시지를 입력하세요…").boundingBox()).width >= 400,
      "work files and preview should not squeeze the composer when one dock cannot fit");

    await window.evaluate((view) => view.setSize(720, 520));
    // At 110% this window is shorter than 528 px, so chat and work take turns (ADR 0017).
    await page.getByRole("group", { name: "채팅과 작업 보기" }).getByRole("button", { name: "작업", exact: true }).click();
    const narrowPanel = page.getByRole("complementary", { name: "Q4 Business Review", exact: true });
    await page.getByRole("complementary", { name: "작업 파일", exact: true })
      .getByRole("button", { name: "report.docx", exact: true }).click();
    const narrowPreview = narrowPanel.frameLocator("iframe");
    await narrowPreview.getByText("Highlights", { exact: true }).waitFor();
    await waitUntil(() => wordPageFits(narrowPreview), "the Word file should refit in the narrow work grid");
    assert.ok(await narrowPanel.evaluate((panel) => !!panel.closest("[data-workspace-grid]")));
    assert.equal(await page.getByRole("dialog").count(), 0);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), 0);

    await window.evaluate((view) => view.setSize(1180, 750));
    await page.locator("#workspace-file-preview").waitFor();
    const composer = page.getByPlaceholder("메시지를 입력하세요…");
    await composer.focus();
    await window.evaluate((view) => view.setSize(1800, 920));
    await files.waitFor();
    assert.ok(await composer.evaluate((input) => document.activeElement === input),
      "restoring the file column should leave the composer focused");
    await files.getByRole("button", { name: "작업 파일 닫기" }).click();
    await artifact.getByRole("heading", { name: "Q4 Business Review", exact: true }).waitFor();
  } finally {
    await window.evaluate((view, [width, height]) => view.setSize(width, height), size);
  }
}

function wordPageFits(frame) {
  return frame.locator(".page").first().evaluate((sheet) => {
    const viewport = document.documentElement;
    const { left, right } = sheet.getBoundingClientRect();
    return left >= 0 && right <= viewport.clientWidth + 1 &&
      viewport.scrollWidth <= viewport.clientWidth + 1;
  });
}

async function checkDemoLayout(app, page, artifact, iframe) {
  const documentAction = page.locator('[data-workspace-toolbar="chat"]').getByRole("button", { name: "문서 작업 열기" });
  const tip = page.locator("[data-control-tooltip]").getByText("문서 작업 열기", { exact: true });
  await documentAction.focus();
  await tip.waitFor();
  await documentAction.press("Escape");
  await tip.waitFor({ state: "hidden" });
  const cardText = page.getByText("Pick a follow-up and I will build it from the report.", { exact: true });
  const demoSizes = await page.getByPlaceholder("메시지를 입력하세요…").evaluate((node) => ({
    input: parseFloat(getComputedStyle(node).fontSize),
    root: parseFloat(getComputedStyle(document.documentElement).fontSize),
  }));
  assert.ok(Math.abs(demoSizes.input - workspaceView.baseSize * demoSizes.root / 16) < 0.1);
  // A2UI cards follow the single base text size (ADR 0031).
  assert.ok(Math.abs(parseFloat(await cardText.evaluate((node) => getComputedStyle(node).fontSize)) -
    workspaceView.baseSize * demoSizes.root / 16) < 0.1);
  for (const name of ["Make slides", "Show how this works", "Done for now"]) {
    const button = page.getByRole("button", { name, exact: true });
    const lines = await button.evaluate((element) => {
      const text = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
      const tops = new Set();
      for (let node = text.nextNode(); node; node = text.nextNode()) {
        if (!node.textContent.trim()) continue;
        const range = document.createRange();
        range.selectNodeContents(node);
        for (const rect of range.getClientRects()) tops.add(Math.round(rect.top));
      }
      return tops.size;
    });
    assert.equal(lines, 1, `${name} should fit on one line within its button`);
  }

  const frame = iframe.contentFrame();
  const fits = () => wordPageFits(frame);
  await waitUntil(fits, "the full Word page should fit when the preview first opens");
  const initialWidth = (await iframe.boundingBox()).width;
  const appWindow = await app.browserWindow(page);
  const size = await appWindow.evaluate((window) => window.getSize());
  try {
    await appWindow.evaluate((window, width) => window.setSize(width, 520), size[0] - 64);
    await waitUntil(async () => {
      const box = await iframe.boundingBox();
      return box && box.width < initialWidth && await fits();
    }, "the Word page should fit again after the desktop window shrinks");
    const heading = artifact.getByRole("heading", { name: "Q4 Business Review", exact: true });
    const before = await heading.boundingBox();
    const scrolled = await frame.locator("html").evaluate(() => {
      window.scrollBy(0, 160);
      return window.scrollY;
    });
    assert.ok(scrolled > 0, "the short window should scroll within the Word preview");
    assert.deepEqual(await heading.boundingBox(), before);
    assert.equal(await page.evaluate(() => window.scrollY), 0);
  } finally {
    await appWindow.evaluate((window, [width, height]) => window.setSize(width, height), size);
  }
}

async function waitUntil(predicate, description, timeout = 8000) {
  const deadline = Date.now() + timeout;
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

// A profile without finished onboarding opens the setup guide beside the chat once.
// The workspace layout checks below expect only the room, chat, preview and file panes.
async function closeSetupGuide(page, { required }) {
  const guide = page.getByRole("complementary", { name: "시작 가이드", exact: true });
  if (required) await guide.waitFor({ timeout: 30000 });
  else if (!(await guide.isVisible())) return;
  await guide.getByRole("button", { name: "시작 가이드 닫기", exact: true }).click();
  await guide.waitFor({ state: "hidden" });
}

async function checkChatControls(page) {
  const settings = page.getByRole("button", { name: /실행기 설정/ });
  await settings.waitFor();
  await page
    .getByText("설치된 CLI와 로그인 상태를 확인하고 있습니다…")
    .waitFor({ state: "hidden", timeout: 30000 });
  if (await settings.isDisabled()) {
    assert.ok(await page.getByRole("button", { name: "CLI에 보내기" }).isDisabled());
    // The setup guide and the composer status each offer a recheck.
    await page.getByRole("button", { name: "다시 점검" }).first().waitFor();
    return;
  }
  await settings.click();
  const engine = await page.getByRole("combobox", { name: "실행기", exact: true }).inputValue();
  const catalog = await page.evaluate(async (id) => {
    const response = await fetch("/api/workbench/runtime/doctor");
    const doctor = await response.json();
    return doctor.runtimes.find((row) => row.id === id);
  }, engine);
  const selected =
    catalog.model != null
      ? catalog.models.find((entry) => entry.id === catalog.model)
      : catalog.models[0];
  assert.ok(selected, `catalog.model (${catalog.model}) must exist in catalog.models`);
  const defaultRow = page.getByRole("button", { name: /^Default/, pressed: true });
  await defaultRow.waitFor();
  const search = page.getByRole("searchbox", { name: "모델 검색" });
  await search.fill(selected.id);
  const selectedRow = page.getByRole("button", { name: selected.label });
  await selectedRow.waitFor();
  await selectedRow.click();
  if (selected.description) assert.ok((await selectedRow.textContent()).includes(selected.description));
  assert.ok(selected.efforts.length > 0, `expected non-empty efforts for ${selected.id}`);
  const effort = page.getByRole("group", { name: "노력 수준" });
  assert.equal(await effort.getByRole("button", { pressed: true }).getAttribute("data-effort"),
    selected.default_effort ?? (selected.efforts.includes("medium") ? "medium" : selected.efforts[0]));
  assert.deepEqual(await effort.locator("[data-effort]").evaluateAll((buttons) => buttons.map((button) => button.dataset.effort)), selected.efforts);
  await page.keyboard.press("Escape");
}

async function checkWorkspaceGrid(page) {
  const input = page.getByRole("textbox", { name: "CLI 입력" });
  const toolbar = page.locator('[data-workspace-toolbar="chat"]');
  for (const [button, title] of [
    ["전송 내용 확인", "전송 내용"],
    ["확인 필요", "확인 필요"],
    ["화면 표시 설정", "화면 표시 설정"],
    ["검색", "명령 팔레트"],
  ]) {
    if (button === "화면 표시 설정") {
      await toolbar.getByRole("button", { name: "채팅 더 보기" }).click();
      await page.getByRole("menuitem", { name: button, exact: true }).click();
    } else {
      const target = button === "전송 내용 확인" ? toolbar :
        button === "확인 필요" ? page.locator("#workspace-conversations") : page;
      await target.getByRole("button", { name: button, exact: true }).click();
    }
    const panel = page.getByRole("complementary", { name: title, exact: true });
    await panel.waitFor();
    assert.ok(await panel.evaluate((element) => !!element.closest("[data-workspace-grid]")));
    await input.fill("패널을 열어 둔 상태에서 작성");
    assert.equal(await page.getByRole("dialog").count(), 0);
    await panel.getByRole("heading", { name: title, exact: true }).press("Escape");
    await panel.waitFor({ state: "hidden" });
  }
  await input.fill("");
}

async function checkCliQueue(page) {
  const url = page.url();
  const doctor = "**/api/workbench/runtime/doctor";
  await page.route(doctor, (route) => route.fulfill({ json: {
    runtimes: [{ id: "claude", label: "Claude Code", available: true, live_input: true }],
    priorities: { chat: ["claude"], document: [], web: [] },
  } }));
  try {
    await page.reload();
    await page.evaluate(() => {
      const network = window.fetch;
      const encode = new TextEncoder();
      const run = "1ebdd5ff-d059-4eb4-a64c-25acded5c385";
      const fixture = window.pookaQueueSmoke = { turns: [], live: [], finish: null };
      window.fetch = (input, init) => {
        const target = String(input);
        if (init?.method === "POST" && target.endsWith("/cli-chat")) {
          fixture.turns.push(JSON.parse(init.body).text);
          const body = new ReadableStream({ start(controller) {
            const send = (event) => controller.enqueue(encode.encode(JSON.stringify(event) + "\n"));
            send({ type: "start", text: "", run, engine: "claude", followup: "queued" });
            send({ type: "text", text: "합성 실행 중" });
            fixture.finish = () => { send({ type: "done", text: "", run }); controller.close(); };
          } });
          return Promise.resolve(new Response(body, { headers: { "Content-Type": "application/x-ndjson" } }));
        }
        if (init?.method === "POST" && target.endsWith(`/cli-runs/${run}/input`)) {
          fixture.live.push(JSON.parse(init.body).text);
          return Promise.resolve(Response.json({ queued: true, preview: "합성 가명 입력", available: true }));
        }
        if (target.includes(`/cli-runs/${run}/events?`)) {
          const frames = [
            { type: "hello", engine: "claude", phase: "running", first: 1, last: 1 },
            { type: "event", seq: 1, phase: "running", at: new Date().toISOString(),
              source: "cli", text: "합성 CLI 출력 스트림" },
          ];
          const body = new ReadableStream({ start(controller) {
            for (const frame of frames) controller.enqueue(encode.encode(JSON.stringify(frame) + "\n"));
            init.signal.addEventListener("abort", () => controller.close(), { once: true });
          } });
          return Promise.resolve(new Response(body, { headers: { "Content-Type": "application/x-ndjson" } }));
        }
        return network(input, init);
      };
    });
    const input = page.getByRole("textbox", { name: "CLI 입력" });
    await input.waitFor();
    const toolbar = page.locator('[data-workspace-toolbar="chat"]');
    const scale = await page.evaluate(() => parseFloat(getComputedStyle(document.documentElement).fontSize) / 16);
    const toolbarText = Math.max(11, workspaceView.baseSize - 1);
    for (const name of ["전송 내용 확인", "채팅 더 보기"]) {
      const action = toolbar.getByRole("button", { name, exact: true });
      const { fontSize, iconSize, height } = await action.evaluate((button) => ({
        fontSize: parseFloat(getComputedStyle(button).fontSize),
        iconSize: button.querySelector("svg").getBoundingClientRect().width,
        height: button.getBoundingClientRect().height,
      }));
      assert.ok(Math.abs(fontSize - toolbarText * scale) < 0.1, `${name} should use ${toolbarText}px type at 100%`);
      assert.ok(Math.abs(iconSize - 14 * scale) < 0.1, `${name} should use a 14px icon at 100%`);
      assert.ok(height >= 28 * scale - 0.1, `${name} should retain a usable pointer target`);
    }
    assert.equal(await page.locator("#cookie-banner-title").count(), 0);
    await input.fill("첫 합성 요청");
    await page.getByRole("button", { name: "Claude Code로 보내기" }).click();
    const reply = page.getByText("합성 실행 중", { exact: true });
    await reply.waitFor();
    await page.getByRole("button", { name: "Claude Code 세션 보기" }).click();
    const terminal = page.getByRole("complementary", { name: "Claude Code 터미널 출력" });
    await terminal.waitFor();
    assert.ok(await terminal.evaluate((panel) => !!panel.closest("[data-workspace-grid]")));
    await terminal.getByText("합성 CLI 출력 스트림", { exact: true }).waitFor();
    await input.fill("터미널 출력 확인 중 작성");
    assert.equal(await page.getByRole("dialog").count(), 0);
    await terminal.getByRole("button", { name: "터미널 출력 닫기" }).click();
    await terminal.waitFor({ state: "hidden" });
    const inputSize = await input.evaluate((node) => parseFloat(getComputedStyle(node).fontSize));
    const replySize = await reply.evaluate((node) => parseFloat(getComputedStyle(node).fontSize));
    assert.ok(Math.abs(inputSize - workspaceView.baseSize * scale) < 0.1);
    assert.ok(Math.abs(replySize - workspaceView.baseSize * scale) < 0.1);
    await input.fill("지금 전달할 추가 메시지");
    await input.press("Enter");
    const queue = page.getByRole("region", { name: "대기 중", exact: true });
    const now = queue.getByRole("button", { name: "지금 보내기" });
    await now.waitFor();
    assert.ok((await queue.boundingBox()).y < (await input.boundingBox()).y);
    const fold = queue.getByRole("button", { name: "대기 1건", exact: true });
    await fold.press("Enter");
    assert.equal(await now.isVisible(), false);
    await fold.press("Enter");
    await input.fill("작성 중인 별도 초안");
    await now.click();
    await queue.waitFor({ state: "hidden" });
    assert.equal(await input.inputValue(), "작성 중인 별도 초안");
    await input.fill("응답 저장 후 보낼 메시지");
    await page.getByRole("button", { name: "대기열에 추가" }).click();
    await page.evaluate(() => window.pookaQueueSmoke.finish());
    await waitUntil(async () => (await page.evaluate(() => window.pookaQueueSmoke.turns)).length === 2,
      "the queued CLI turn should start after the active reply is saved");
    assert.deepEqual(await page.evaluate(() => ({
      turns: window.pookaQueueSmoke.turns, live: window.pookaQueueSmoke.live,
    })), { turns: ["첫 합성 요청", "응답 저장 후 보낼 메시지"], live: ["지금 전달할 추가 메시지"] });
    await page.evaluate(() => window.pookaQueueSmoke.finish());
  } finally {
    await page.unroute(doctor);
    await page.goto(url);
  }
}

async function fileProtection(page, room, operation, data) {
  const reply = await page.evaluate(async ({ room, operation, data }) => {
    const response = await fetch(`/api/workbench/conversations/${room}/file-pseudonyms`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ format: "txt", operation, data }),
    });
    return { status: response.status, result: await response.json() };
  }, { room, operation, data });
  assert.equal(reply.status, 200, JSON.stringify(reply.result));
  return reply.result;
}

async function checkRuntimeDiagnostics(app, page, root) {
  const chat = page.url();
  await page.goto(new URL("/settings/runtime", chat).href);
  await page.getByRole("heading", { name: "앱 정보" }).waitFor();
  const cookies = page.getByRole("button", { name: "선택 쿠키 거부" });
  if (await cookies.isVisible()) await cookies.click();
  const bytes = await download(
    app, page, page.getByRole("button", { name: "진단 JSON 저장" }),
    path.join(root, "pooka-diagnostics.json"),
  );
  const report = JSON.parse(bytes.toString("utf8"));
  assert.deepEqual(Object.keys(report), ["desktop", "runtimes"]);
  assert.equal(report.desktop.app_version, require("./package.json").version);
  assert.equal(report.desktop.veilkit_version, resolveVeilkitPin().version);
  assert.match(report.desktop.storage_revision, /^\d{4}_/);
  assert.ok(report.desktop.os_version);
  assert.ok(report.runtimes.length);
  for (const runtime of report.runtimes)
    assert.deepEqual(Object.keys(runtime), ["id", "version", "installed", "auth", "available", "protected"]);
  await page.goto(chat);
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

async function checkMemoryRelease(app, page, profileInfo, approved, profile) {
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
  const db = new DatabaseSync(path.join(profile, "media", "pooka.sqlite3"));
  try {
    db.exec("PRAGMA busy_timeout = 3000");
    const update = db.prepare("UPDATE monitor_rules SET next_due = ? WHERE name = ?");
    assert.equal(update.run(sqliteDate(Date.now() + 1000), unloadedScheduleName).changes, 1);
    const posted = db.prepare(`
      SELECT COUNT(*) AS count FROM monitor_runs
      JOIN monitor_rules ON monitor_rules.id = monitor_runs.rule_id
      WHERE monitor_rules.name = ? AND monitor_runs.status = 'REMINDER_POSTED'
    `);
    // An out-of-band next_due change sends no wake event; the scheduler polls every 15 s when idle.
    await waitUntil(() => posted.get(unloadedScheduleName).count === 1,
      "the schedule worker should post with the chat window and UI server unloaded", 30000);
  } finally {
    db.close();
  }
  const reopened = app.waitForEvent("window", { timeout: 30000 });
  await selectTray(app, "open-chat");
  const restored = await reopened;
  await restored.waitForURL(/\/chat\/?$/, { timeout: 30000 });
  await restored.getByRole("button", { name: "문서 작업 열기" }).first().waitFor();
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
  await restored.locator(`aside[data-room-width="${workspaceView.roomWidth}"]`).waitFor();
  await restored.locator("html.dark").waitFor();
  await restored.waitForFunction(() =>
    getComputedStyle(document.documentElement).getPropertyValue("--color-background").trim() === "#2e3440",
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
    const env = { ...process.env, DEBUG: "false", POOKA_SMOKE_DEMO: "1" };
    delete env.ELECTRON_RUN_AS_NODE;
    const source =
      (process.env.POOKA_SMOKE_SOURCE ?? process.env.AGENT_KIT_SMOKE_SOURCE) ===
      "1";
    const executablePath = source ? require("electron") : packagedExecutable();
    const fresh = path.join(root, "pooka");
    const previous = path.join(root, "Agent Kit");
    let fileId, approved, userId, roomId, reminderIds, pseudonym;
    const originalText = Buffer.from("가상 연락처 010-0000-9876\r\n", "utf8");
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
          resources: process.resourcesPath,
        }));
        assert.equal(running.name, "pooka");
        assert.equal(fs.realpathSync(running.data), fs.realpathSync(profile));
        if (launch === 0 && !source) {
          const runtime = path.join(running.resources, "runtime");
          verifyBundledSkills(runtime);
          const metadata = JSON.parse(fs.readFileSync(path.join(runtime, "veilkit-bundle.json"), "utf8"));
          const selection = resolveVeilkitPin();
          assert.equal(metadata.commit, selection.commit);
          if (selection.sha256) assert.equal(metadata.sha256, selection.sha256);
          if (selection.moduleSha256) assert.equal(metadata.moduleSha256, selection.moduleSha256);
        }
        const page = await app.firstWindow({ timeout: 60000 });
        await page.waitForURL(/\/chat\/?$/, { timeout: 60000 });
        if (launch === 1) await expectMissedAndStart(page, roomId, reminderIds);
        const viewSettings = await page.evaluate(() => window.agentKitDesktop.getWorkspaceView());
        if (launch === 0) {
          const { theme: _theme, ...withoutTheme } = defaults;
          assert.deepEqual(viewSettings, withoutTheme);
          const layoutButton = page.getByRole("button", { name: "More chat actions" });
          await layoutButton.click();
          await page.getByRole("menuitem", { name: "Appearance settings" }).click();
          const panel = page.getByRole("complementary", { name: "Appearance settings" });
          await panel.getByRole("radio", { name: "Dark" }).focus();
          await page.keyboard.press("Space");
          await panel.getByRole("combobox", { name: "Dark theme" }).selectOption("nord");
          const appFont = panel.getByRole("combobox", { name: "App font" });
          assert.equal(await appFont.inputValue(), "app");
          const input = page.locator("#cli-message-input");
          const inputFonts = () => input.evaluate((element) => ({
            text: getComputedStyle(element).fontFamily,
            placeholder: getComputedStyle(element, "::placeholder").fontFamily,
          }));
          await waitUntil(async () => (await inputFonts()).text.startsWith('"Pretendard Variable"'),
            "the app should default to Pretendard");
          assert.deepEqual(await input.evaluate((node) => [
            getComputedStyle(node).fontSize,
            getComputedStyle(node, "::placeholder").fontSize,
          ]), Array(2).fill(`${defaults.baseSize}px`));
          assert.ok(await page.evaluate(async () =>
            (await document.fonts.load('12px "Pretendard Variable"', "가명 사본 확인")).length > 0));
          const defaultFonts = await inputFonts();
          assert.equal(defaultFonts.text, defaultFonts.placeholder);
          await appFont.selectOption("custom");
          const fontGroup = panel.getByRole("group", { name: "App font" });
          const fontName = fontGroup.getByRole("textbox", { name: "Installed font family" });
          const applyFont = fontGroup.getByRole("button", { name: "Apply font" });
          await fontName.fill("Pooka Smoke Missing Font 65432");
          await applyFont.click();
          const fontError = fontGroup.getByRole("alert");
          await fontError.waitFor();
          assert.equal(await fontName.getAttribute("aria-invalid"), "true");
          assert.equal((await page.evaluate(() => window.agentKitDesktop.getWorkspaceView())).uiFont, "app");
          assert.deepEqual(await inputFonts(), defaultFonts);
          await fontName.fill(workspaceView.uiFont);
          await fontError.waitFor({ state: "hidden" });
          await applyFont.click();
          await waitUntil(async () => (await inputFonts()).text.startsWith('"Courier New"'),
            "the app should immediately use its selected local family");
          assert.equal((await inputFonts()).text, (await inputFonts()).placeholder);
          for (const [label, key] of [
            ["Row spacing", "density"], ["List width", "roomWidth"], ["Reading width", "readingWidth"],
            ["Interface size", "uiScale"], ["Base text size", "baseSize"], ["Chat line spacing", "chatLineHeight"],
          ]) {
            await panel.getByRole("slider", { name: label }).evaluate((input, next) => {
              Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(input, next);
              input.dispatchEvent(new Event("input", { bubbles: true }));
              input.dispatchEvent(new Event("change", { bubbles: true }));
            }, String(workspaceView[key]));
          }
          await panel.getByRole("combobox", { name: "Language", exact: true }).selectOption("ko");
          await page.waitForFunction(() => document.documentElement.lang === "ko");
          await waitUntil(
            () => app.evaluate(() => globalThis.smokeMenu?.getMenuItemById("open-chat")?.label === "채팅 열기"),
            "the native tray should use Korean",
          );
          await page.getByRole("complementary", { name: "화면 표시 설정" }).getByRole("button", { name: "화면 표시 설정 닫기" }).click();
          assert.deepEqual(await page.evaluate(() => window.agentKitDesktop.getWorkspaceView()), workspaceView);
        } else {
          assert.deepEqual(viewSettings, workspaceView);
          await waitUntil(() => page.locator("#cli-message-input").evaluate((input) =>
            getComputedStyle(input).fontFamily.startsWith('"Courier New"')),
          "the app font should survive a native restart");
        }
        await page.locator('html[lang="ko"]').waitFor();
        await page.getByRole("button", { name: "문서 작업 열기" }).first().waitFor();
        await closeSetupGuide(page, { required: launch === 0 });
        if (launch === 0 && !source) await checkRuntimeDiagnostics(app, page, root);
        await checkChatControls(page);
        if (launch === 0) {
          await checkWorkspaceGrid(page);
          await checkCliQueue(page);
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
          approved = await approveWorkbook(app, page, root);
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
        if (!source && launch === 0 && resolveVeilkitPin().version === "0.1.1" &&
            fs.existsSync(path.join(running.resources, "runtime", "korean-ner", "manifest.json"))) {
          const masked = await fileProtection(page, roomId, "mask", originalText.toString("base64"));
          pseudonym = masked.data;
          const copy = Buffer.from(pseudonym, "base64").toString("utf8");
          assert.match(copy, /\[\[veilkit:[a-f0-9]{32}:1\]\]/);
          assert.ok(!copy.includes("010-0000-9876"));
          const checked = await fileProtection(page, roomId, "verify", pseudonym);
          assert.equal(checked.sha256, masked.sha256);
        } else if (launch === 1 && pseudonym) {
          const restored = await fileProtection(page, roomId, "restore", pseudonym);
          assert.deepEqual(Buffer.from(restored.data, "base64"), originalText);
          assert.equal(restored.unresolved, 0);
        }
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
          reminderIds = [];
          for (const name of offlineScheduleNames) reminderIds.push(await setReminder(page, roomId, name));
          assert.ok(reminderIds.every(Boolean));
          assert.ok(await setReminder(page, roomId, unloadedScheduleName));
          ports.add(await checkMemoryRelease(app, page, profileInfo, approved, profile));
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
