const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const {
  profilePath,
  databasePath,
  signingKey,
  startChild,
  startSidecar,
  stopChild,
  paths,
} = require("./runtime.cjs");

test("profile selection preserves installed data and honors explicit user-data-dir", (t) => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "pooka-profiles-"));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const current = path.join(root, "pooka");
  assert.equal(profilePath(root), current);
  fs.mkdirSync(current); // Chromium may already have created an empty profile.
  assert.equal(
    databasePath(current),
    path.join(current, "media", "pooka.sqlite3"),
  );
  for (const name of ["Agent Kit", "agent-kit-desktop"]) {
    const old = path.join(root, name);
    fs.mkdirSync(path.join(old, "media"), { recursive: true });
    const saved = path.join(old, "media", "agent_kit.sqlite3");
    fs.writeFileSync(saved, "");
    assert.equal(profilePath(root), old);
    assert.equal(databasePath(old), saved);
    assert.equal(
      profilePath(root, path.join(root, "custom")),
      path.join(root, "custom"),
    );
    const key = signingKey(old);
    assert.equal(signingKey(profilePath(root)), key);
    fs.rmSync(old, { recursive: true });
  }
  const old = path.join(root, "Agent Kit");
  signingKey(old);
  assert.equal(profilePath(root), old);
  signingKey(current);
  assert.equal(profilePath(root), current);
  fs.mkdirSync(path.join(current, "media"));
  for (const file of ["agent_kit.sqlite3", "pooka.sqlite3"])
    fs.writeFileSync(path.join(current, "media", file), "");
  assert.equal(
    databasePath(current),
    path.join(current, "media", "pooka.sqlite3"),
  );
});

test("a profile keeps its signing key across launches", (t) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "pooka-"));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  assert.equal(signingKey(dir), signingKey(dir));
  assert.ok(signingKey(dir).length >= 64);
});
test("desktop waits for its own child's ready record", async () => {
  const children = new Set();
  const address = await startChild(
    process.execPath,
    ["-e", "console.log('AGENTKIT_READY {\"port\":4212}')"],
    {},
    children,
    () => {},
  );
  assert.equal(address.port, 4212);
});
test("failed sidecar start rejects", async () => {
  await assert.rejects(
    startChild(
      process.execPath,
      ["-e", "process.exit(1)"],
      {},
      new Set(),
      () => {},
    ),
  );
});
test("the sidecar starts with ONNX Runtime telemetry disabled", async (t) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "pooka-sidecar-"));
  const children = new Set();
  t.after(async () => {
    await Promise.all([...children].map(stopChild));
    fs.rmSync(dir, { recursive: true, force: true, maxRetries: 3 });
  });
  fs.writeFileSync(path.join(dir, "sidecar.py"), `
    const ready = { port: 4212, telemetry: process.env.ORT_DISABLE_TELEMETRY };
    console.log("AGENTKIT_READY " + JSON.stringify(ready));
  `);
  const address = await startSidecar(
    { python: process.execPath, scripts: dir, backend: dir },
    { ...process.env, ORT_DISABLE_TELEMETRY: "0" },
    children,
    () => {},
  );
  assert.equal(address.telemetry, "1");
});
test("packaged resources resolve inside the installation", () => {
  const root = path.join(os.tmpdir(), "pooka installation", "resources", "runtime");
  const win = process.platform === "win32";
  assert.deepEqual(paths(root, true), {
    backend: path.join(root, "backend"),
    web: path.join(root, "web"),
    python: win
      ? path.join(root, "python", "python.exe")
      : path.join(root, "python", "bin", "python3"),
    node: path.join(root, win ? "node.exe" : "node"),
    scripts: root,
  });
});
test("a separate preview is limited to a document route on the app origin", () => {
  const { isLocalDocument } = require("./preview.cjs");
  const origin = "http://127.0.0.1:3003";
  const id = "ede88c34-0ba6-4a09-834b-f0c28983d515";
  for (const p of [
    "/api/files/" + id,
    "/api/conversations/" + id + "/workspace/sample.xlsx/preview",
  ])
    assert.equal(isLocalDocument(origin + p, origin), true);
  for (const url of [
    origin + "/api/auth/me",
    origin + "/api/conversations/" + id + "/workspace/a%2Fsecret",
    "https://site.test/api/files/" + id,
  ])
    assert.equal(isLocalDocument(url, origin), false);
});

const { EventEmitter } = require("node:events");
const { workspaceController } = require("./runtime.cjs");

function fakeDesktop() {
  const state = {
    launches: 0,
    mounts: 0,
    reveals: 0,
    destroys: 0,
    faults: 0,
    quitting: false,
    accept: false,
  };
  let controller;
  function resource() {
    const child = Object.assign(new EventEmitter(), {
      exitCode: null,
      signalCode: null,
    });
    child.stdin = {
      end: () =>
        queueMicrotask(() => {
          child.exitCode = 0;
          child.emit("exit");
          controller.exited(child);
        }),
    };
    return {
      child,
      origin: "http://127.0.0.1:" + String(4000 + state.launches),
    };
  }
  const hooks = {
    isQuitting: () => state.quitting,
    async launch() {
      state.launches++;
      return resource();
    },
    async mount() {
      state.mounts++;
    },
    reveal() {
      state.reveals++;
    },
    destroy() {
      state.destroys++;
    },
    async confirm() {
      return state.accept;
    },
    reportExit() {
      state.faults++;
    },
  };
  controller = workspaceController(hooks);
  return { state, hooks, controller };
}
test("native activations share one UI, cancellation preserves it, and an intentional unload allows a new generation", async () => {
  const { state, controller } = fakeDesktop();
  await Promise.all([controller.show(), controller.show()]);
  const first = controller.active;
  assert.equal(state.launches, 1);
  assert.equal(state.mounts, 1);
  assert.equal(state.reveals, 1);
  await controller.unload();
  assert.equal(controller.active, first);
  assert.equal(state.destroys, 0);
  state.accept = true;
  await Promise.all([
    controller.unload(),
    controller.show(),
    controller.show(),
  ]);
  assert.equal(first.child.exitCode, 0);
  assert.notEqual(controller.active.origin, first.origin);
  assert.equal(state.launches, 2);
  assert.equal(state.mounts, 2);
  assert.equal(state.destroys, 1);
  assert.equal(state.faults, 0);
  controller.exited(first.child);
  assert.ok(controller.active);
  controller.exited(controller.active.child);
  assert.equal(controller.active, null);
  assert.equal(state.faults, 1);
  await controller.show();
  state.accept = false;
  await controller.unload({ silent: true, guard: () => false });
  assert.ok(controller.active);
  assert.equal(state.destroys, 2);
  await controller.unload({ silent: true, guard: () => true });
  assert.equal(controller.active, null);
  assert.equal(state.destroys, 3);
});

test("quit while a child is preparing prevents opening a renderer or launching another child", async () => {
  const { state, controller, hooks } = fakeDesktop();
  let release, started;
  const gate = new Promise((r) => (release = r));
  const preparing = new Promise((r) => (started = r));
  const launch = hooks.launch;
  let child;
  hooks.launch = async () => {
    const resource = await launch();
    child = resource.child;
    started();
    await gate;
    return resource;
  };
  // Provide the delayed launcher before constructing this controller.
  const delayed = workspaceController(hooks);
  const open = delayed.show();
  await preparing;
  state.quitting = true;
  delayed.quit();
  release();
  await Promise.all([open, delayed.show()]);
  assert.equal(state.launches, 1);
  assert.equal(state.mounts, 0);
  assert.equal(child.exitCode, 0);
  assert.equal(delayed.active, null);
  assert.equal(controller.active, null);
});

test("stopping the actual UI child uses EOF and leaves other tracked children running", async (t) => {
  const { stopChild } = require("./runtime.cjs");
  const children = new Set();
  t.after(() => Promise.all([...children].map(stopChild)));
  const script =
    'process.stdin.once("end",()=>process.exit(0));process.stdin.resume();console.log(\'AGENTKIT_READY {"port":4000}\')';
  const start = () =>
    startChild(process.execPath, ["-e", script], {}, children, () => {});
  const api = await start();
  const ui = await start();
  await Promise.all([stopChild(ui.child), stopChild(ui.child)]);
  assert.equal(ui.child.exitCode, 0);
  assert.ok(children.has(api.child));
  assert.equal(api.child.exitCode, null);
});

test("only a well-formed analytics.json gives the backend usage-statistics IDs", () => {
  const { analyticsEnv } = require("./runtime.cjs");
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "pooka-analytics-"));
  try {
    assert.deepEqual(analyticsEnv(root), {});
    fs.writeFileSync(path.join(root, "analytics.json"), JSON.stringify({ measurement_id: "G-AB12CD34", api_secret: "s3cret_value" }));
    assert.deepEqual(analyticsEnv(root), { ANALYTICS_MEASUREMENT_ID: "G-AB12CD34", ANALYTICS_API_SECRET: "s3cret_value" });
    fs.writeFileSync(path.join(root, "analytics.json"), JSON.stringify({ measurement_id: "UA-1", api_secret: "s3cret_value" }));
    assert.deepEqual(analyticsEnv(root), {});
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});
