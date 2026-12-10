// Exercise a packaged app with a new synthetic profile. Optional arguments: executable and evidence parent directory.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { DatabaseSync } = require("node:sqlite");
const test = require("node:test");
const { packagedExecutable } = require("./packaged-executable.cjs");
const resolveFrontend = (name) =>
  require.resolve(name, { paths: [path.resolve(__dirname, "../frontend")] });
const { expect } = require(resolveFrontend("@playwright/test"));
const { _electron: electron } = require(resolveFrontend("playwright"));

const title = "주간 마감 확인";
const labels = ["남은 업무 확인", "마감 자료 보관", "담당자에게 인계"];
const scheduleRequest = "매주 금요일 4시에 이 방에 마감 체크리스트를 올려 줘.";

async function dismissCookieNotice(page) {
  const button = page.getByRole("button", { name: /선택 쿠키 거부|Reject optional/ });
  if (await button.isVisible()) await button.click();
  await button.waitFor({ state: "hidden" });
}

test(
  "packaged weekly checklist persists in chat and coalesces missed runs after restart",
  { timeout: 180_000 },
  async (t) => {
    const executable = packagedExecutable(process.argv[2]);
    const outputRoot = path.resolve(process.argv[3] ?? os.tmpdir());
    fs.mkdirSync(outputRoot, { recursive: true });
    const evidence = fs.mkdtempSync(path.join(outputRoot, "pooka-checklist-evidence-"));
    const profile = fs.mkdtempSync(path.join(os.tmpdir(), "pooka-checklist-profile-"));
    fs.writeFileSync(path.join(profile, "workspace-view.json"), JSON.stringify({ locale: "ko" }), { mode: 0o600 });
    const report = { executable, cliPosts: 0, registrations: 0, missedApprovals: 0, otherConfirms: 0, steps: [] };
    t.diagnostic("Evidence: " + evidence);
    function record(action, details = {}) {
      report.steps.push({ action, time: new Date().toISOString(), ...details });
      t.diagnostic(action);
    }
    let app;
    async function start() {
      const env = { ...process.env, DEBUG: "false", NEXT_TELEMETRY_DISABLED: "1" };
      delete env.ELECTRON_RUN_AS_NODE;
      app = await electron.launch({
        executablePath: report.executable,
        args: ["--user-data-dir=" + profile],
        env,
        timeout: 60000,
      });
      const runtime = await app.evaluate(({ app }) => ({
        profile: app.getPath("userData"),
        packaged: app.isPackaged,
        version: app.getVersion(),
      }));
      assert.equal(fs.realpathSync(runtime.profile), fs.realpathSync(profile));
      assert.equal(runtime.packaged, true);
      const page = await app.firstWindow({ timeout: 60000 });
      page.setDefaultTimeout(20000);
      await page.waitForURL(/\/chat\/?$/, { timeout: 60000 });
      page.on("request", (request) => {
        if (request.method() !== "POST") return;
        if (request.url().endsWith("/cli-chat")) report.cliPosts++;
        if (request.url().endsWith("/confirm")) {
          if (request.url().includes("/proposals/")) report.registrations++;
          else report.otherConfirms++;
        }
        if (request.url().endsWith("/schedules/missed/run")) report.missedApprovals++;
      });
      return page;
    }
    async function data(page, endpoint) {
      return page.evaluate(async (url) => {
        const response = await fetch(url);
        if (!response.ok) throw Error(response.status + " " + url);
        return response.json();
      }, endpoint);
    }
    async function closeSetupGuide(page) {
      const guide = page.getByRole("complementary", { name: "시작 가이드", exact: true });
      if (await guide.isVisible()) {
        await guide.getByRole("button", { name: "시작 가이드 닫기", exact: true }).click();
        await guide.waitFor({ state: "hidden" });
      }
    }
    async function openHistory(page) {
      await page.getByRole("button", { name: "예약", exact: true }).click();
      const work = page.getByRole("region", { name: "예약 작업" });
      const rule = work
        .locator("section")
        .filter({ has: page.getByRole("heading", { name: title }) });
      await rule.getByRole("button", { name: "실행 기록", exact: true }).click();
      return rule;
    }
    try {
      let page = await start();
      const input = page.getByLabel("CLI 입력");
      await input.waitFor();
      await closeSetupGuide(page);
      await dismissCookieNotice(page);
      await input.fill(scheduleRequest);
      await page.getByRole("button", { name: "예약 제안 보기" }).click();
      const proposal = page.getByRole("region", { name: "예약 제안" });
      await expect(proposal.getByLabel("업무")).toHaveValue("checklist");
      await proposal.getByLabel("예약 이름").fill(title);
      await proposal.getByLabel("체크리스트 항목", { exact: true }).fill(labels.join("\n"));
      await proposal.getByRole("button", { name: "예약 미리보기" }).click();
      await expect(proposal.getByText("다음 실행 예상", { exact: false })).toBeVisible();
      for (const label of labels)
        await expect(proposal.getByText(label, { exact: true })).toBeVisible();
      const nextDue = await proposal.locator("time").getAttribute("datetime");
      assert.ok(Date.parse(nextDue) > Date.now());
      assert.equal(report.registrations, 0);
      await proposal.screenshot({ path: path.join(evidence, "checklist-preview.png") });
      record("실행 전에 요일·시각·실제 다음 회차와 세 항목이 보이고 등록 건수는 0", { nextDue });
      const confirmed = page.waitForResponse(
        (r) => r.url().endsWith("/confirm") && r.request().method() === "POST",
      );
      await proposal.getByRole("button", { name: "예약 확정" }).click();
      const response = await confirmed;
      assert.ok(response.ok());
      const saved = await response.json();
      const rulePrefix = new URL(response.url()).pathname.split("/proposals/")[0];
      const historyPath = rulePrefix + "/" + saved.id + "/history";
      const roomId = rulePrefix.split("/conversations/")[1].split("/")[0];
      const messagesPath = "/api/conversations/" + roomId + "/messages";
      const rules = await data(page, rulePrefix);
      assert.equal(rules.length, 1);
      assert.equal(report.registrations, 1);
      await expect(
        page.getByRole("status").filter({ hasText: "POOKA에 예약을 등록했습니다." }),
      ).toBeVisible();
      await expect(input).toHaveValue("");
      record("예약을 확정하자 제출한 원문이 입력란에서 지워짐");
      let rule = await openHistory(page);
      await rule.getByRole("button", { name: "지금 확인", exact: true }).click();
      const firstBox = rule.getByRole("checkbox", { name: labels[0], exact: true });
      await expect(firstBox).toHaveCount(1, { timeout: 20000 });
      await expect(rule.getByText("모델 호출 없음", { exact: true })).toBeVisible();
      for (const label of labels)
        await expect(rule.getByRole("checkbox", { name: label })).not.toBeChecked();
      const patched = page.waitForResponse(
        (r) => r.url().endsWith("/checklist/0") && r.request().method() === "PATCH",
      );
      await firstBox.focus();
      await firstBox.press("Space");
      assert.equal((await patched).status(), 204);
      await expect(firstBox).toBeChecked();
      await page.keyboard.press("Escape");
      await expect(page.getByRole("region", { name: "예약 작업" })).toHaveCount(0);
      await expect(page.getByLabel("채팅 메시지").getByText(title, { exact: true })).toHaveCount(
        1,
        { timeout: 20000 },
      );
      await expect(page.getByLabel("채팅 메시지").getByRole("listitem")).toHaveText(labels);
      await dismissCookieNotice(page);
      await page
        .getByRole("region", { name: "에이전트 대화", exact: true })
        .screenshot({ path: path.join(evidence, "checklist-room.png") });
      record("열려 있던 채팅 본문에 중복 없이 제목과 세 항목 표시");
      const initial = await data(page, historyPath);
      const posted = await data(page, messagesPath);
      assert.equal(posted.total, 1);
      assert.equal(posted.items[0].role, "assistant");
      assert.equal(initial[0].status, "CHECKLIST_POSTED");
      assert.ok(initial[0].checklist[0].checked);
      record("예약 한 건에서 첫 회차를 실행해 방 메시지 한 건 게시, 키보드로 1개 완료", {
        registrationCount: rules.length,
        firstRun: initial[0].id,
        messages: posted.total,
      });
      await app.close();
      app = null;
      // Wait for the sidecar to release SQLite locks before updating next_due offline.
      const dbPath = path.join(profile, "media", "pooka.sqlite3");
      const syntheticDue =
        new Date(Date.parse(nextDue) - 21 * 86400_000)
          .toISOString()
          .slice(0, -1)
          .replace("T", " ") + "000";
      const deadline = Date.now() + 10000;
      for (;;) {
        const db = new DatabaseSync(dbPath);
        try {
          db.exec("PRAGMA busy_timeout = 5000");
          assert.equal(
            db
              .prepare("UPDATE monitor_rules SET next_due = ? WHERE name = ?")
              .run(syntheticDue, title).changes,
            1,
          );
          break;
        } catch (error) {
          if (!/locked|busy/i.test(String(error)) || Date.now() >= deadline) throw error;
          await new Promise((resolve) => setTimeout(resolve, 150));
        } finally {
          db.close();
        }
      }
      page = await start();
      await closeSetupGuide(page);
      // Missed runs open in a pane beside the chat; the composer stays available.
      const review = page.getByRole("complementary", { name: "놓친 예약", exact: true });
      await expect(review.getByRole("heading", { name: title })).toBeVisible({ timeout: 20000 });
      await dismissCookieNotice(page);
      await page.getByLabel("CLI 입력").waitFor();
      const before = await data(page, historyPath);
      assert.equal(before.filter((run) => run.status === "CHECKLIST_POSTED").length, 1);
      assert.ok(before.find((run) => run.id === initial[0].id).checklist[0].checked);
      const missed = await data(page, "/api/workbench/schedules/missed");
      assert.ok(missed[0].missed_count >= 2);
      record("동일 프로필 재실행 후 체크 상태 보존, 밀린 여러 회차를 먼저 보여줌", {
        missed: missed[0].missed_count,
        syntheticDue,
        successfulBeforeDecision: 1,
      });
      await review.getByRole("button", { name: "지금 한 번 실행" }).click();
      await review.waitFor({ state: "hidden" });
      await page
        .getByRole("complementary", { name: "대화", exact: true })
        .getByRole("button", { name: scheduleRequest, exact: true })
        .click();
      await expect(page.getByLabel("채팅 메시지").getByText(title, { exact: true })).toHaveCount(
        2,
        { timeout: 20000 },
      );
      await expect(page.getByLabel("채팅 메시지").getByRole("listitem")).toHaveText([
        ...labels,
        ...labels,
      ]);
      await dismissCookieNotice(page);
      rule = await openHistory(page);
      const boxes = rule.getByRole("checkbox", { name: labels[0] });
      await expect(boxes).toHaveCount(2, { timeout: 20000 });
      await expect(boxes.last()).toBeChecked();
      for (const label of labels)
        await expect(rule.getByRole("checkbox", { name: label }).first()).not.toBeChecked();
      await dismissCookieNotice(page);
      await rule.locator("ol").screenshot({ path: path.join(evidence, "checklist-history.png") });
      const history = (await data(page, historyPath)).filter(
        (run) => run.status === "CHECKLIST_POSTED",
      );
      const room = await data(page, messagesPath);
      assert.equal(history.length, 2);
      assert.equal(new Set(history.map((run) => run.id)).size, 2);
      assert.equal(room.total, 2);
      for (const message of room.items)
        for (const label of labels) assert.ok(message.content.includes(label));
      assert.equal(report.registrations, 1);
      assert.equal(report.cliPosts, 0);
      assert.equal(report.missedApprovals, 1);
      assert.equal(report.otherConfirms, 0);
      record("밀린 세 회차를 한 번 실행, 새 체크리스트는 미완료 3개, 이전 체크는 유지", {
        actualMissed: missed[0].missed_count,
        runs: history.map((run) => ({
          id: run.id,
          checked: run.checklist.map((item) => item.checked),
        })),
        messages: room.total,
        missedApprovals: report.missedApprovals,
        cliPosts: report.cliPosts,
        registrations: report.registrations,
      });
      report.pass = true;
    } catch (error) {
      report.error = String(error.stack || error);
      if (app) {
        const page = app.windows().find((window) => !window.isClosed());
        if (page)
          await page.screenshot({ path: path.join(evidence, "failure.png") }).catch(() => {});
      }
      throw error;
    } finally {
      try {
        if (app) await app.close();
      } finally {
        fs.rmSync(profile, { recursive: true, force: true });
        fs.writeFileSync(path.join(evidence, "result.json"), JSON.stringify(report, null, 2) + "\n");
      }
    }
  },
);
