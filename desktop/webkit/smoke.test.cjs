const assert = require("node:assert/strict");
const { spawn, execFileSync } = require("node:child_process");
const fs = require("node:fs/promises");
const http = require("node:http");
const os = require("node:os");
const path = require("node:path");
const { createInterface } = require("node:readline");
const { test } = require("node:test");
const { setTimeout: delay } = require("node:timers/promises");

const app = path.join(__dirname, "out", "POOKA WebKit.app");
const executable = path.join(app, "Contents/MacOS/pooka-webkit");
const frameworkNames = /com\.apple\.WebKit\.(?:WebContent|Networking|GPU)(?:\.Development)?$/;

function rows() {
  return execFileSync("/bin/ps", ["-axo", "pid=,ppid=,rss=,comm="], { encoding: "utf8" })
    .trim().split("\n").map((line) => {
      const [, pid, parent, rss, command] = line.trim().match(/^(\d+)\s+(\d+)\s+(\d+)\s+(.+)$/) ?? [];
      return { pid: +pid, parent: +parent, rss: +rss, command: command ?? "" };
    });
}

function sample(pid, baseline, webkit) {
  const all = rows();
  const tree = new Set([pid]);
  let size = 0;
  while (size !== tree.size) {
    size = tree.size;
    for (const row of all) if (tree.has(row.parent)) tree.add(row.pid);
  }
  const children = all.filter((r) => tree.has(r.pid));
  const workers = webkit ? all.filter((r) =>
    !baseline.has(r.pid) && !tree.has(r.pid) && frameworkNames.test(r.command),
  ) : [];
  const sum = (list) => Math.round(list.reduce((total, r) => total + r.rss, 0) / 1024);
  return {
    hostTreeMiB: sum(children), webkitWorkersMiB: sum(workers),
    totalMiB: sum([...children, ...workers]),
    children: children.filter((r) => r.pid !== pid).map((r) => path.basename(r.command)),
    workerCount: workers.length,
  };
}

async function series(pid, baseline, webkit) {
  const samples = [];
  for (let attempt = 0; attempt < 3; attempt++) {
    samples.push(sample(pid, baseline, webkit));
    if (attempt !== 2) await delay(500);
  }
  return samples;
}

async function denyAnonymous(port) {
  const response = await fetch(`http://127.0.0.1:${port}/api/auth/me`);
  assert.equal(response.status, 403);
}

test("WebKit bundle opens its workspace, retires the view and restores settings", { timeout: 180000 }, async (t) => {
  await fs.access(executable);
  const profile = await fs.mkdtemp(path.join(os.tmpdir(), "pooka-webkit-smoke-"));
  t.after(() => fs.rm(profile, { recursive: true, force: true }));
  let reached = 0;
  const probe = http.createServer((_, response) => { ++reached; response.writeHead(204).end(); });
  probe.on("upgrade", (_, socket) => { ++reached; socket.destroy(); });
  await new Promise((resolve) => probe.listen(0, "127.0.0.1", resolve));
  t.after(() => probe.close());
  const before = new Set(rows().map((row) => row.pid));
  const child = spawn(executable, ["--smoke", "--user-data-dir", profile, "--probe-port", String(probe.address().port)],
    { stdio: ["ignore", "pipe", "pipe"] });
  const exit = new Promise((resolve, reject) => {
    child.once("error", reject);
    child.once("exit", (code, signal) => resolve({ code, signal }));
  });
  t.after(async () => {
    if (child.exitCode === null && child.signalCode === null) child.kill("SIGKILL");
    await exit;
  });

  const output = createInterface({ input: child.stdout });
  const errors = [];
  child.stderr.on("data", (chunk) => errors.push(chunk.toString()));
  let first, reopened;
  for await (const line of output) {
    const state = line.match(/^WK_READY (\d) (\d+) (\d+) ([a-f0-9-]+)$/i);
    if (state) {
      const [, phase, api, ui, user] = state;
      await denyAnonymous(api);
      await denyAnonymous(ui);
      const denied = await fetch(`http://127.0.0.1:${api}/__pooka/desktop-session`, { method: "POST" });
      assert.equal(denied.status, 403);
      if (phase === "1") {
        first = { api, ui, user };
        const competing = spawn(executable, ["--smoke", "--user-data-dir", profile], { stdio: "ignore" });
        const locked = await new Promise((resolve) => competing.once("exit", resolve));
        assert.equal(locked, 1);
        await delay(2000);
        const memory = await series(child.pid, before, true);
        assert.ok(memory.every((row) => row.workerCount > 0 && !row.children.some((name) => name.includes("Electron"))));
        t.diagnostic("WebKit workspace RSS MiB " + JSON.stringify(memory));
      } else {
        reopened = { api, ui, user };
      }
    }
    if (line === "WK_RETIRED") {
      assert.ok(first);
      await assert.rejects(fetch(`http://127.0.0.1:${first.ui}/chat`));
      await denyAnonymous(first.api);
      await delay(2000);
      const memory = await series(child.pid, before, true);
      assert.ok(memory.every((row) => !row.children.includes("node")));
      t.diagnostic("WebKit retired RSS MiB " + JSON.stringify(memory));
    }
  }
  assert.deepEqual(await exit, { code: 0, signal: null }, errors.join(""));
  assert.ok(first && reopened);
  assert.equal(first.api, reopened.api);
  assert.equal(first.user, reopened.user);
  assert.notEqual(first.ui, reopened.ui);
  assert.equal(reached, 0, "the webview must never contact the other loopback port");
  const settings = JSON.parse(await fs.readFile(path.join(profile, "workspace-view.json"), "utf8"));
  assert.equal(settings.locale, "ko");
  assert.equal(settings.theme, "dark");
});

test("Electron baseline runs the same chat screen for comparison", {
  timeout: 90000, skip: process.env.POOKA_COMPARE_ELECTRON !== "1",
}, async (t) => {
  const desktop = path.resolve(__dirname, "..");
  const { _electron } = require(require.resolve("playwright", { paths: [path.resolve(desktop, "../frontend")] }));
  const profile = await fs.mkdtemp(path.join(os.tmpdir(), "pooka-electron-memory-"));
  t.after(() => fs.rm(profile, { recursive: true, force: true }));
  const packaged = process.env.POOKA_ELECTRON_EXECUTABLE;
  const application = await _electron.launch({
    executablePath: packaged || require(path.join(desktop, "node_modules/electron")),
    args: [...(packaged ? [] : [desktop]), "--user-data-dir=" + profile],
    env: { ...process.env, POOKA_SMOKE_DEMO: "1" },
  });
  try {
    const page = await application.firstWindow();
    await page.waitForURL(/127\.0\.0\.1:\d+\/chat$/);
    await page.locator("[data-chat-room-heading]").waitFor();
    assert.equal(await page.evaluate(async () => (await fetch("/api/auth/me")).ok &&
      (await fetch("/api/workbench/schedules/missed")).ok), true);
    await delay(2000);
    t.diagnostic((packaged ? "Packaged Electron" : "Source Electron") + " workspace RSS MiB " +
      JSON.stringify(await series(application.process().pid, new Set(), false)));
  } finally {
    await application.close();
  }
});
