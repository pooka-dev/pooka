const assert = require("node:assert/strict");
const { createHash } = require("node:crypto");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const test = require("node:test");
const { packagedExecutable } = require("./packaged-executable.cjs");

const { _electron: electron } = require(
  require.resolve("playwright", {
    paths: [path.join(__dirname, "../frontend")],
  }),
);

async function readAcceptance(page, ids) {
  return page.evaluate(async (ids) => {
    const root = "/api/workbench/conversations/" + ids.room;
    const doc = root + "/documents/runs/" + ids.document;
    async function read(url) {
      const res = await fetch(url);
      if (!res.ok) throw Error(String(res.status) + " " + url);
      return res;
    }
    async function digest(url) {
      const h = await crypto.subtle.digest(
        "SHA-256",
        await (await read(url)).arrayBuffer(),
      );
      return Array.from(new Uint8Array(h), (b) =>
        b.toString(16).padStart(2, "0"),
      ).join("");
    }
    const run = await (await read(root + "/monitors/runs/" + ids.run)).json();
    const document = await (await read(doc)).json();
    return {
      status: document.status,
      current: document.is_current,
      version: document.draft_file_id,
      businessDate: run.notice_review.business_date,
      selected: run.notice_review.selected,
      sources: await Promise.all(
        document.evidence.map(async (e) => ({
          ...e.notice_source,
          downloadedHash: await digest("/api/files/" + e.notice_source.id),
        })),
      ),
      originalHash: await digest("/api/files/" + ids.workbook),
      approvedHash: await digest(doc + "/approved-file"),
    };
  }, ids);
}

test(
  "the packaged app reopens its accepted effective notice in the same room",
  { timeout: 240000 },
  async (t) => {
    const executable = packagedExecutable(process.argv[2]);
    const output = path.resolve(process.argv[3] ?? os.tmpdir());
    fs.mkdirSync(output, { recursive: true });
    const evidence = fs.mkdtempSync(
      path.join(output, "pooka-notice-evidence-"),
    );
    const profile = fs.mkdtempSync(
      path.join(os.tmpdir(), "pooka-notice-profile-"),
    );
    fs.writeFileSync(
      path.join(profile, "workspace-view.json"),
      JSON.stringify({ locale: "ko" }),
      { mode: 0o600 },
    );
    const report = { pass: false };
    t.diagnostic(evidence);
    let app;
    async function launch() {
      const env = {
        ...process.env,
        NEXT_TELEMETRY_DISABLED: "1",
        ORT_DISABLE_TELEMETRY: "1",
      };
      delete env.ELECTRON_RUN_AS_NODE;
      app = await electron.launch({
        executablePath: executable,
        args: ["--user-data-dir=" + profile],
        env,
        timeout: 60000,
      });
      const info = await app.evaluate(({ app }) => ({
        packaged: app.isPackaged,
        profile: app.getPath("userData"),
        version: app.getVersion(),
      }));
      assert.equal(info.packaged, true);
      assert.equal(fs.realpathSync(info.profile), fs.realpathSync(profile));
      report.version = info.version;
      const page = await app.firstWindow();
      await page.waitForURL(/\/chat\/?$/, { timeout: 60000 });
      return page;
    }
    try {
      const hash = createHash("sha256");
      for await (const bytes of fs.createReadStream(executable))
        hash.update(bytes);
      report.executableSha256 = hash.digest("hex");
      const page = await launch();
      const room = await page.evaluate(async () => {
        const response = await fetch("/api/conversations", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ title: "합성 공지 회차" }),
        });
        if (!response.ok) throw Error(String(response.status));
        return (await response.json()).id;
      });
      await page.goto(new URL("/chat?id=" + room, page.url()).href);
      const cookie = page.getByRole("button", { name: "선택 쿠키 거부" });
      if (await cookie.isVisible()) await cookie.click();
      await page.getByRole("button", { name: "예약", exact: true }).click();
      const { exerciseEffectiveNotice } =
        await import("../frontend/e2e/effective-notice.mjs");
      const ids = await exerciseEffectiveNotice(page, room, (name, locator) =>
        locator.screenshot({ path: path.join(evidence, name + ".png") }),
      );
      report.records = ids;
      report.beforeRestart = await readAcceptance(page, ids);
      await app.close();
      app = null;
      const reopened = await launch();
      report.restored = await readAcceptance(reopened, ids);
      assert.deepEqual(report.restored, report.beforeRestart);
      assert.equal(report.restored.status, "APPROVED");
      assert.equal(report.restored.current, true);
      assert.equal(report.restored.version, ids.approved);
      assert.notEqual(
        report.restored.originalHash,
        report.restored.approvedHash,
      );
      assert.ok(
        report.restored.sources.some(
          (source) =>
            source?.revision === "R2" &&
            source.sha256 === source.downloadedHash &&
            source.id === report.restored.selected["T-17"],
        ),
      );
      report.pass = true;
    } catch (error) {
      report.error = String(error);
      throw error;
    } finally {
      try {
        if (app) await app.close();
      } finally {
        fs.rmSync(profile, { recursive: true, force: true });
        fs.writeFileSync(
          path.join(evidence, "result.json"),
          JSON.stringify(report, null, 2) + "\n",
        );
      }
    }
  },
);
