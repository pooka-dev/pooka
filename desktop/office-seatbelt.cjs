const fs = require("node:fs");
const path = require("node:path");
const { spawn } = require("node:child_process");
const { randomBytes } = require("node:crypto");
const { once } = require("node:events");
const { createInterface } = require("node:readline");

function packagedLaunchSettings(resources) {
  const archive = path.join(resources, "app.asar");
  const { extractFile } = require("@electron/asar");
  const main = extractFile(archive, "main.cjs").toString("utf8");
  const runtime = extractFile(archive, "runtime.cjs").toString("utf8");
  const config = main.match(/^  const env = \{\r?\n([\s\S]*?)^  \};/m)?.[1];
  if (!config || !main.includes("if (app.isPackaged) env.NODE_BIN = p.node;")) {
    throw Error("Cannot derive the sidecar environment from the installed launcher");
  }
  const literals = Object.fromEntries(
    [...config.matchAll(/^    ([A-Z][A-Z_0-9]+): "([^"]*)",\r?$/gm)].map((match) => [match[1], match[2]]),
  );
  const dynamic = {
    AGENT_KIT_SESSION: "secret", SECRET_KEY: "accountKey", API_KEY: "accountKey.slice(0, 42)",
    POOKA_MONITOR_POWER_STATE: "powerState", AI_MODEL: 'scriptedDemo ? "demo" : "cli"',
    MEDIA_DIR: 'path.join(data, "media")', OFFICE_WORKSPACE_DIR: 'path.join(data, "media", "workspaces")',
    SQLITE_DB_PATH: "databasePath(data)", OFFICECLI_BIN: "path.join(", KORDOC_DIR: 'path.join(bin, "kordoc")',
    ARCHIFY_DIR: 'path.join(bin, "archify")', PATH: "[",
  };
  const keys = [...config.matchAll(/^    ([A-Z][A-Z_0-9]+):/gm)].map((match) => match[1]);
  if (!["PII_MODE", "PII_STRICT", "ENVIRONMENT"].every((key) => Object.hasOwn(literals, key)) ||
      keys.some((key) => !Object.hasOwn(literals, key) && !Object.hasOwn(dynamic, key)) ||
      Object.entries(dynamic).some(([key, value]) => !config.includes("    " + key + ": " + value))) {
    throw Error("Installed launcher sidecar settings differ from the acceptance runner");
  }
  const usesHelper = main.includes("await startSidecar(p, env, children, onExit)");
  if (usesHelper) {
    if (!runtime.includes('{ cwd: paths.backend, env: { ...env, ORT_DISABLE_TELEMETRY: "1" } }')) {
      throw Error("Cannot reproduce the installed launcher's sidecar override");
    }
    literals.ORT_DISABLE_TELEMETRY = "1";
  } else if (!main.includes('{ cwd: p.backend, env }')) {
    throw Error("Cannot verify the installed launcher sidecar entry point");
  }
  return literals;
}

async function openSidecar(plan, env) {
  const resources = path.resolve(path.dirname(plan.executable), "../Resources");
  const runtime = path.join(resources, "runtime");
  const media = path.join(plan.home, "media");
  const bin = path.join(runtime, "backend", ".bin");
  const secret = randomBytes(32).toString("hex");
  const key = randomBytes(48).toString("hex");
  const launch = packagedLaunchSettings(resources);
  fs.mkdirSync(media, { recursive: true });
  const powerState = path.join(plan.home, "monitor-power");
  const sidecarEnv = {
    ...env, ...launch, AGENT_KIT_SESSION: secret, SECRET_KEY: key, API_KEY: key.slice(0, 42),
    POOKA_MONITOR_POWER_STATE: powerState, AI_MODEL: "cli",
    MEDIA_DIR: media, OFFICE_WORKSPACE_DIR: path.join(media, "workspaces"),
    SQLITE_DB_PATH: path.join(media, "pooka.sqlite3"),
    OFFICECLI_BIN: path.join(bin, "officecli"), KORDOC_DIR: path.join(bin, "kordoc"),
    ARCHIFY_DIR: path.join(bin, "archify"),
    PATH: [path.join(plan.home, ".local", "bin"), "/opt/homebrew/bin", "/usr/local/bin", env.PATH]
      .filter(Boolean).join(path.delimiter),
    NODE_BIN: path.join(runtime, "node"),
  };
  if (plan.sidecarOrtEnv === "unset") delete sidecarEnv.ORT_DISABLE_TELEMETRY;
  if (plan.sidecarOrtEnv === "0") sidecarEnv.ORT_DISABLE_TELEMETRY = "0";
  const child = spawn(
    path.join(runtime, "python/bin/python3"),
    [path.join(runtime, "sidecar.py")],
    {
      cwd: path.join(runtime, "backend"),
      env: sidecarEnv,
      stdio: ["pipe", "pipe", "ignore"],
    },
  );
  child.stdin.on("error", () => {});
  const lines = createInterface({ input: child.stdout });
  async function close() {
    if (child.exitCode !== null || child.signalCode !== null) return;
    const exited = once(child, "exit");
    const deadline = setTimeout(() => child.kill("SIGKILL"), 15_000);
    deadline.unref();
    child.stdin.end();
    try {
      const [code, signal] = await exited;
      if (code !== 0 || signal) throw Error("Installed sidecar shutdown: " + (signal ?? code));
    } finally {
      clearTimeout(deadline);
    }
  }
  try {
    const info = await new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        child.kill();
        reject(Error("Installed sidecar startup timed out"));
      }, 60_000);
      const exited = (code) => failed(Error("Installed sidecar exited before startup (" + code + ")"));
      const failed = (error) => {
        clearTimeout(timer);
        reject(error);
      };
      child.once("error", failed);
      child.once("exit", exited);
      lines.on("line", (line) => {
        if (!line.startsWith("AGENTKIT_READY ")) return;
        try {
          const ready = JSON.parse(line.slice("AGENTKIT_READY ".length));
          if (!Number.isInteger(ready.port) || ready.port < 1 || ready.port > 65535 ||
              typeof ready.access !== "string") throw Error("Invalid sidecar ready frame");
          clearTimeout(timer);
          child.removeListener("exit", exited);
          resolve(ready);
        } catch (error) {
          failed(error);
        }
      });
    });
    const release = JSON.parse(fs.readFileSync(path.join(runtime, "desktop-release.json")));
    return {
      runtime: {
        packaged: true, version: release.app_version, piiModeFromPackagedLauncher: launch.PII_MODE,
        ortDisableFromPackagedLauncher: launch.ORT_DISABLE_TELEMETRY ?? null,
        ortDisablePassedToSidecar: {
          present: Object.hasOwn(sidecarEnv, "ORT_DISABLE_TELEMETRY"),
          value: sidecarEnv.ORT_DISABLE_TELEMETRY ?? null,
        },
      },
      close,
      async post(url, data) {
        const response = await fetch("http://127.0.0.1:" + info.port + url.replace(/^\/api(?:\/workbench)?\//, "/api/v1/"), {
          method: "POST", headers: {
            "Content-Type": "application/json", Authorization: "Bearer " + info.access,
            "x-agent-kit-session": secret,
          },
          body: JSON.stringify(data), redirect: "error", signal: AbortSignal.timeout(25_000),
        });
        const body = await response.json().catch(() => ({}));
        return {
          status: response.status,
          body: { ...body, code: body.error?.code ?? body.code, detail: body.error?.message ?? body.detail },
        };
      },
    };
  } catch (error) {
    await close().catch(() => {});
    throw error;
  }
}

module.exports = { openSidecar };
