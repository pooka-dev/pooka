const fs = require("node:fs");
const path = require("node:path");
const { createHash } = require("node:crypto");

const sha256 = (data) => createHash("sha256").update(data).digest("hex");

function launchEnvironment(home, injectOrt) {
  const allowed = /^(PATH|LANG|LC_[A-Z_]+|SYSTEMROOT|WINDIR|SYSTEMDRIVE|COMSPEC|PATHEXT|PROGRAMFILES.*|NUMBER_OF_PROCESSORS|PROCESSOR_ARCHITECTURE|DISPLAY|WAYLAND_DISPLAY|DBUS_SESSION_BUS_ADDRESS|XAUTHORITY)$/i;
  const env = Object.fromEntries(Object.entries(process.env).filter(([name]) => allowed.test(name)));
  const homeDirectories = {
    HOME: home,
    CFFIXED_USER_HOME: home,
    USERPROFILE: home,
    APPDATA: path.join(home, "AppData", "Roaming"),
    LOCALAPPDATA: path.join(home, "AppData", "Local"),
    XDG_CONFIG_HOME: path.join(home, ".config"),
    XDG_CACHE_HOME: path.join(home, ".cache"),
    XDG_DATA_HOME: path.join(home, ".local", "share"),
    TMP: path.join(home, "tmp"),
  };
  for (const dir of Object.values(homeDirectories)) fs.mkdirSync(dir, { recursive: true });
  const windowsHome = process.platform === "win32" ? {
    HOMEDRIVE: path.parse(home).root.slice(0, 2),
    HOMEPATH: home.slice(2),
  } : {};
  return {
    ...env, ...homeDirectories, ...windowsHome,
    TEMP: homeDirectories.TMP, TMPDIR: homeDirectories.TMP,
    ...(injectOrt && { ORT_DISABLE_TELEMETRY: "1" }),
    ...(process.env.DEBUG && { ELECTRON_ENABLE_LOGGING: "1" }),
    NEXT_TELEMETRY_DISABLED: "1",
  };
}

async function post(page, url, data) {
  return page.evaluate(async ({ url, data }) => {
    const response = await fetch(url, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data), redirect: "error", signal: AbortSignal.timeout(25_000),
    });
    return { status: response.status, body: await response.json().catch(() => ({})) };
  }, { url, data });
}

async function accept(send, entry, output, row) {
  const input = fs.readFileSync(entry.path);
  if (sha256(input) !== entry.inputSha256) throw Error("Input changed after preflight");
  const room = await send("/api/conversations", { title: "Office reacceptance" });
  if (room.status !== 201 || !/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(room.body.id)) {
    throw Error("Could not create an isolated conversation (HTTP " + room.status + ")");
  }
  const endpoint = "/api/workbench/conversations/" + room.body.id + "/file-pseudonyms";
  const format = path.extname(entry.file).slice(1);
  async function operate(operation, data) {
    const { status, body } = await send(endpoint, {
      operation, format, data: data.toString("base64"),
    });
    const step = {
      status, code: body.code, detail: body.detail, changed: body.changed,
      unresolved: body.unresolved, sha256: body.sha256, hasData: body.data != null,
      removedParts: body.removed_parts,
    };
    row[operation] = step;
    if (status !== 200 || entry.expected === "block") return;
    if (body.operation !== operation || !Number.isSafeInteger(step.changed) ||
        step.changed < 0 || step.unresolved !== 0 || !Array.isArray(step.removedParts) ||
        !step.removedParts.every((part) => typeof part === "string")) {
      throw Error("Invalid " + operation + " response");
    }
    if (operation === "verify") {
      if (step.hasData || step.changed !== 0 || step.sha256 !== sha256(data)) {
        throw Error("Verification did not attest the supplied copy");
      }
      return;
    }
    if (typeof body.data !== "string" || !body.data) throw Error("Missing " + operation + " bytes");
    const bytes = Buffer.from(body.data, "base64");
    if (bytes.toString("base64") !== body.data || sha256(bytes) !== step.sha256) {
      throw Error("Invalid " + operation + " bytes or SHA-256");
    }
    const artifact = path.join(output, operation + "-" + entry.file);
    fs.writeFileSync(artifact, bytes, { flag: "wx" });
    step.artifact = path.basename(artifact);
    return bytes;
  }
  const masked = await operate("mask", input);
  if (masked) {
    await operate("verify", masked);
    if (row.verify.status === 200) await operate("restore", masked);
  }
}

async function openApp(plan, env) {
  const { _electron } = require(require.resolve("playwright", {
    paths: [path.join(__dirname, "../frontend")],
  }));
  const profile = path.join(plan.home, "electron-profile");
  const app = await _electron.launch({
    executablePath: plan.executable,
    args: ["--user-data-dir=" + profile],
    env,
    timeout: 60_000,
  });
  try {
    const runtime = await app.evaluate(({ app }) => {
      const fs = process.getBuiltinModule("node:fs");
      const path = process.getBuiltinModule("node:path");
      const launcher = fs.readFileSync(path.join(app.getAppPath(), "main.cjs"), "utf8");
      return {
        packaged: app.isPackaged,
        profile: app.getPath("userData"),
        version: app.getVersion(),
        piiModeDeclaredByPackagedLauncher: launcher.match(/\bPII_MODE:\s*["']([\w-]+)["']/)?.[1] ?? null,
      };
    });
    if (!runtime.packaged || fs.realpathSync(runtime.profile) !== fs.realpathSync(profile)) {
      throw Error("Expected the packaged app and the requested disposable profile");
    }
    delete runtime.profile;
    const page = await app.firstWindow({ timeout: 60_000 });
    await page.waitForURL(/\/chat\/?$/, { timeout: 60_000 });
    const url = new URL(page.url());
    if (url.protocol !== "http:" || url.hostname !== "127.0.0.1") {
      throw Error("Expected the authenticated loopback application");
    }
    return { runtime, close: () => app.close(), post: (url, data) => post(page, url, data) };
  } catch (error) {
    await app.close().catch(() => {});
    throw error;
  }
}

async function main(plan) {
  const result = { cases: {}, closed: false, entryPoint: plan.sidecar ? "bundled-sidecar" : "electron" };
  let app;
  try {
    const env = launchEnvironment(plan.home, plan.injectOrt);
    app = plan.sidecar ? await require("./office-seatbelt.cjs").openSidecar(plan, env) : await openApp(plan, env);
    result.runtime = app.runtime;
    for (const entry of plan.cases) {
      const row = result.cases[entry.file] = {};
      try {
        await accept(app.post, entry, plan.output, row);
      } catch (error) {
        row.error = error.message;
      }
    }
  } catch (error) {
    result.error = error.message;
  } finally {
    if (app) {
      try {
        await app.close();
        result.closed = true;
      } catch (error) {
        result.closeError = error.message;
      }
    }
    console.log(JSON.stringify(result));
  }
}

main(JSON.parse(fs.readFileSync(0, "utf8")));
