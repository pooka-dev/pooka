const { spawn } = require("node:child_process");
const { createInterface } = require("node:readline");
const fs = require("node:fs");
const path = require("node:path");
const { randomBytes } = require("node:crypto");

// Check historical profile names to reopen existing signing keys and media.
function profilePath(appData, explicitPath) {
  if (explicitPath) return path.resolve(explicitPath);
  const current = path.join(appData, "pooka");
  const candidates = [
    current,
    path.join(appData, "Agent Kit"),
    path.join(appData, "agent-kit-desktop"),
  ];
  return (
    candidates.find(
      (dir) =>
        fs.existsSync(path.join(dir, "signing-key")) ||
        fs.existsSync(databasePath(dir)),
    ) ?? current
  );
}

function databasePath(profile) {
  const media = path.join(profile, "media");
  const current = path.join(media, "pooka.sqlite3");
  const legacy = path.join(media, "agent_kit.sqlite3");
  return !fs.existsSync(current) && fs.existsSync(legacy) ? legacy : current;
}

function signingKey(data) {
  fs.mkdirSync(data, { recursive: true, mode: 0o700 });
  const file = path.join(data, "signing-key");
  try {
    fs.writeFileSync(file, randomBytes(48).toString("hex"), {
      flag: "wx",
      mode: 0o600,
    });
  } catch (err) {
    if (err.code !== "EEXIST") throw err;
  }
  return fs.readFileSync(file, "utf8");
}

function startChild(file, args, options, children, onExit) {
  return new Promise((resolve, reject) => {
    const child = spawn(file, args, {
      ...options,
      stdio: ["pipe", "pipe", "pipe"],
      windowsHide: true,
    });
    children.add(child);
    child.stdin.on("error", () => {}); // The child may have already closed its parent pipe.
    const lines = createInterface({ input: child.stdout });
    child.stderr.resume();
    let ready = false;
    const timer = setTimeout(() => {
      child.kill();
      reject(Object.assign(new Error("Local service startup timed out"), { code: "SERVICE_TIMEOUT" }));
    }, 120000);
    child.once("error", (err) => {
      clearTimeout(timer);
      children.delete(child);
      reject(err);
    });
    child.once("exit", () => {
      clearTimeout(timer);
      children.delete(child);
      if (ready) onExit(child);
      else reject(Object.assign(new Error("Local service exited before startup"), { code: "SERVICE_EARLY_EXIT" }));
    });
    lines.on("line", (line) => {
      if (ready || !line.startsWith("AGENTKIT_READY ")) return;
      try {
        const result = JSON.parse(line.slice("AGENTKIT_READY ".length));
        if (
          !Number.isInteger(result.port) ||
          result.port < 1 ||
          result.port > 65535
        )
          throw new Error("Invalid port");
        ready = true;
        clearTimeout(timer);
        resolve({ ...result, child });
      } catch (err) {
        child.kill();
        reject(err);
      }
    });
  });
}

function startSidecar(paths, env, children, onExit) {
  return startChild(
    paths.python,
    [path.join(paths.scripts, "sidecar.py")],
    { cwd: paths.backend, env: { ...env, ORT_DISABLE_TELEMETRY: "1" } },
    children,
    onExit,
  );
}

const stopping = new WeakMap();
function stopChild(child) {
  if (child.exitCode !== null || child.signalCode !== null)
    return Promise.resolve();
  if (stopping.has(child)) return stopping.get(child);
  const stopped = new Promise((resolve) => {
    const deadline = setTimeout(() => child.kill("SIGKILL"), 4000);
    deadline.unref();
    child.once("exit", () => {
      clearTimeout(deadline);
      resolve();
    });
    child.stdin.end();
  });
  stopping.set(child, stopped);
  return stopped;
}

// Serialize menu, Dock and second-instance activations with the native confirmation dialog.
function workspaceController({
  launch,
  mount,
  reveal,
  destroy,
  confirm,
  isQuitting,
  reportExit,
}) {
  let current = null;
  let queue = Promise.resolve();
  function perform(operation) {
    const result = queue.then(() => {
      if (!isQuitting()) return operation();
    });
    queue = result.catch(() => {});
    return result;
  }
  async function release() {
    const old = current;
    current = null; // Revoke the allowed renderer origin before the child releases its port.
    destroy();
    if (old) await stopChild(old.child);
  }
  return {
    get active() {
      return current;
    },
    show() {
      return perform(async () => {
        if (current) {
          reveal();
          return;
        }
        const next = await launch();
        if (isQuitting()) {
          await stopChild(next.child);
          return;
        }
        current = next;
        try {
          await mount(next);
        } catch (err) {
          if (current === next) {
            await release();
            if (!isQuitting()) throw err;
          }
        }
      });
    },
    unload(options = {}) {
      const { silent = false, guard } = options;
      return perform(async () => {
        const expected = current;
        if (
          expected &&
          (!guard || guard()) &&
          (silent || (await confirm())) &&
          current === expected &&
          (!guard || guard()) &&
          !isQuitting()
        )
          await release();
      });
    },
    exited(child) {
      if (current?.child !== child) return;
      current = null;
      destroy();
      if (!isQuitting()) reportExit();
    },
    quit() {
      current = null;
      destroy();
    },
  };
}

function paths(root, packaged) {
  const win = process.platform === "win32";
  const backend = path.join(root, "backend");
  return {
    backend,
    web: path.join(root, packaged ? "web" : "frontend"),
    python: packaged
      ? path.join(root, "python", win ? "python.exe" : "bin/python3")
      : path.join(backend, ".venv", win ? "Scripts/python.exe" : "bin/python"),
    node: packaged
      ? path.join(root, win ? "node.exe" : "node")
      : process.execPath,
    scripts: packaged ? root : __dirname,
  };
}

/**
 * Usage-statistics IDs a release build carries in runtime/analytics.json. Without the file, or
 * with a malformed one, the backend gets no IDs and sends nothing.
 */
function analyticsEnv(root) {
  try {
    const config = JSON.parse(fs.readFileSync(path.join(root, "analytics.json"), "utf8"));
    if (!/^G-[A-Z0-9]{4,15}$/.test(config.measurement_id) ||
        typeof config.api_secret !== "string" || !/^[A-Za-z0-9_-]{8,64}$/.test(config.api_secret)) return {};
    return { ANALYTICS_MEASUREMENT_ID: config.measurement_id, ANALYTICS_API_SECRET: config.api_secret };
  } catch {
    return {};
  }
}

module.exports = {
  analyticsEnv,
  profilePath,
  databasePath,
  signingKey,
  startChild,
  startSidecar,
  stopChild,
  workspaceController,
  paths,
};
