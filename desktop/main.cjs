const {
  app,
  BrowserWindow,
  session,
  Menu,
  Tray,
  powerMonitor,
  dialog,
  shell,
  safeStorage,
} = require("electron");
// Each sandboxed (opaque-origin) frame gets its own process, so a script artifact that never
// stops cannot stall the app screen or another artifact (P04).
app.commandLine.appendSwitch("enable-features", "IsolateSandboxedIframes:grouping/per-document");
const path = require("node:path");
const fs = require("node:fs");
const os = require("node:os");
const { randomBytes } = require("node:crypto");
const {
  analyticsEnv,
  paths,
  profilePath,
  databasePath,
  signingKey,
  startChild,
  startSidecar,
  stopChild,
  workspaceController,
} = require("./runtime.cjs");

const { readWorkspaceView, registerWorkspaceView } = require("./workspace-view.cjs");
const { registerApprovedExport } = require("./approved-export.cjs");
const { isArtifactRequest, registerArtifactFrames } = require("./artifact-frames.cjs");
const { createApiKeys, registerApiKeys } = require("./api-keys.cjs");
const { createExtensionSecrets, registerExtensionSecrets } = require("./extension-secrets.cjs");
const { registerWorkspaceFolders } = require("./workspace-folder.cjs");
const { isLocalDocument, openDocument } = require("./preview.cjs");
const { installers, isStableTag, checkDesktopUpdate } = require("./release-channel.cjs");
const nativeMessages = require("./native-messages.json");
const { defaults: workspaceDefaults } = require("./workspace-view-options.json");

const children = new Set();
let window,
  tray,
  foreground,
  quitting = false;
let locale = workspaceDefaults.locale;
const copy = () => nativeMessages[locale];
function errorMessage(error) {
  if (error.code === "SERVICE_TIMEOUT") return copy().serviceTimeout;
  if (error.code === "SERVICE_EARLY_EXIT") return copy().serviceEarlyExit;
  return error.message;
}
function showError(error) {
  if (!quitting) dialog.showErrorBox(copy().windowError, errorMessage(error));
}
function show() {
  return foreground?.show().catch(showError);
}
function stopChildren() {
  for (const child of children) void stopChild(child);
}
function destroyWindows() {
  const prior = window;
  window = undefined;
  if (!prior || prior.isDestroyed()) return;
  for (const preview of prior.getChildWindows()) {
    if (!preview.isDestroyed()) preview.destroy();
  }
  prior.destroy();
}

async function start() {
  const root = app.isPackaged
    ? path.join(process.resourcesPath, "runtime")
    : path.join(__dirname, "..");
  const data = app.getPath("userData");
  try { locale = readWorkspaceView(data).locale; } catch { /* Appearance controls can retry an unreadable profile. */ }
  const powerState = path.join(data, "monitor-power");
  fs.rmSync(powerState, { force: true });
  function recordPower(value) {
    const pending = powerState + ".new";
    try {
      fs.writeFileSync(pending, value, { mode: 0o600 });
      fs.renameSync(pending, powerState);
    } catch {
      console.error("Could not record desktop power state.");
    }
  }
  powerMonitor.on("suspend", () => recordPower("suspended"));
  powerMonitor.on("resume", () => recordPower(String(Date.now())));
  const p = paths(root, app.isPackaged);
  const secret = randomBytes(32).toString("hex");
  const accountKey = signingKey(data);
  const bin = path.join(p.backend, ".bin");
  const scriptedDemo =
    process.env.POOKA_SMOKE_DEMO === "1" &&
    !!app.commandLine.getSwitchValue("user-data-dir");
  const env = {
    ...process.env,
    AGENT_KIT_SESSION: secret,
    SECRET_KEY: accountKey,
    API_KEY: accountKey.slice(0, 42),
    DEBUG: "false",
    POOKA_MONITOR_POWER_STATE: powerState,
    ENVIRONMENT: "local",
    AI_MODEL: scriptedDemo ? "demo" : "cli",
    PII_MODE: "rules",
    PII_STRICT: "true",
    MEDIA_DIR: path.join(data, "media"),
    OFFICE_WORKSPACE_DIR: path.join(data, "media", "workspaces"),
    SQLITE_DB_PATH: databasePath(data),
    OFFICECLI_BIN: path.join(
      bin,
      process.platform === "win32" ? "officecli.exe" : "officecli",
    ),
    KORDOC_DIR: path.join(bin, "kordoc"),
    ARCHIFY_DIR: path.join(bin, "archify"),
    PATH: [
      path.join(os.homedir(), ".local", "bin"),
      ...(process.platform === "win32"
        ? [process.env.APPDATA && path.join(process.env.APPDATA, "npm")]
        : ["/opt/homebrew/bin", "/usr/local/bin"]),
      process.env.PATH,
    ].filter(Boolean).join(path.delimiter),
    PYTHONDONTWRITEBYTECODE: "1",
    PYTHONUTF8: "1",
    NEXT_TELEMETRY_DISABLED: "1",
    COOKIE_SECURE: "false",
    POOKA_RELEASE_BUILD: app.isPackaged ? "1" : "0",
    ...analyticsEnv(root),
  };
  if (app.isPackaged) env.NODE_BIN = p.node;
  const onExit = () => {
    if (!quitting) {
      quitting = true;
      dialog.showErrorBox(
        "pooka",
        copy().serviceExit,
      );
      app.quit();
    }
  };
  const api = await startSidecar(p, env, children, onExit);
  const apiURL = "http://127.0.0.1:" + api.port;
  const apiKeys = createApiKeys({ profile: data, apiURL, appKey: env.API_KEY, safeStorage });
  await apiKeys.load();
  const extensionSecrets = createExtensionSecrets({
    profile: data,
    safeStorage,
    send: async (slug, init) => {
      const response = await fetch(
        `${apiURL}/api/v1/extensions/${encodeURIComponent(slug)}/secrets`,
        {
          ...init,
          redirect: "error",
          headers: {
            "Content-Type": "application/json",
            "X-API-Key": env.API_KEY,
            "X-Agent-Kit-Session": secret,
          },
        },
      );
      if (!response.ok) {
        const text = await response.text().catch(() => "");
        throw new Error(text || `Extension secret sync failed (${response.status})`);
      }
      return response.json();
    },
  });
  await extensionSecrets.load();
  const webEnv = {
    AGENT_KIT_SESSION: secret,
    BACKEND_URL: apiURL,
    NODE_ENV: "production",
    NODE_OPTIONS: "--max-old-space-size=384",
    POOKA_SMOKE_DEMO: scriptedDemo ? "1" : "0",
    NEXT_TELEMETRY_DISABLED: "1",
    COOKIE_SECURE: "false",
    PATH: env.PATH,
    SystemRoot: process.env.SystemRoot,
    TEMP: os.tmpdir(),
    TMPDIR: os.tmpdir(),
    HOME: os.homedir(),
  };
  if (!app.isPackaged) webEnv.ELECTRON_RUN_AS_NODE = "1";
  if (quitting) return;
  const work = session.fromPartition("pooka-" + randomBytes(8).toString("hex"));
  work.setPermissionRequestHandler((_contents, _permission, callback) =>
    callback(false),
  );
  work.setPermissionCheckHandler(() => false);
  work.webRequest.onBeforeRequest((details, cb) => {
    if (isArtifactRequest(details)) return cb({ cancel: true });
    const u = new URL(details.url);
    const active = foreground?.active;
    const allowed =
      !!active &&
      (u.origin === active.origin ||
        details.url === `ws://127.0.0.1:${api.port}/api/v1/ws/agent` ||
        ["blob:", "data:", "about:"].includes(u.protocol));
    cb({ cancel: !allowed });
  });
  work.webRequest.onBeforeSendHeaders((details, cb) => {
    const headers = details.requestHeaders;
    const active = foreground?.active;
    // Opaque-origin documents (script artifacts and anything inside them) never get credentials.
    if (!active || isArtifactRequest(details) || details.initiatorOrigin === "null")
      return cb({ cancel: true });
    if (new URL(details.url).origin === active.origin)
      headers["x-agent-kit-session"] = active.token;
    else if (details.url === `ws://127.0.0.1:${api.port}/api/v1/ws/agent`)
      headers["x-agent-kit-session"] = secret;
    else return cb({ cancel: true });
    cb({ requestHeaders: headers });
  });
  for (const [name, value] of [
    ["access_token", api.access],
    ["refresh_token", api.refresh],
  ]) {
    await work.cookies.set({
      // Loopback cookies survive renderer retirement in this launch-only partition.
      url: apiURL,
      path: "/",
      name,
      value,
      httpOnly: true,
      sameSite: "strict",
    });
  }
  const memoryPrefsPath = path.join(data, "desktop-memory-prefs.json");
  let autoUnloadHidden = false;
  try {
    const raw = JSON.parse(fs.readFileSync(memoryPrefsPath, "utf8"));
    if (typeof raw?.autoUnloadHidden === "boolean") autoUnloadHidden = raw.autoUnloadHidden;
  } catch { /* Default stays false when no preference file exists yet. */ }
  let autoUnloadTimer = null;
  let autoUnloadEpoch = 0;
  const AUTO_UNLOAD_IDLE_MS = 15 * 60 * 1000;
  function clearAutoUnloadTimer() {
    autoUnloadEpoch += 1;
    if (autoUnloadTimer) {
      clearTimeout(autoUnloadTimer);
      autoUnloadTimer = null;
    }
  }
  function saveAutoUnloadPref(enabled) {
    autoUnloadHidden = enabled;
    const pending = memoryPrefsPath + ".new";
    try {
      fs.writeFileSync(pending, JSON.stringify({ autoUnloadHidden: enabled }), { mode: 0o600 });
      fs.renameSync(pending, memoryPrefsPath);
    } catch { /* Non-fatal if profile disk is temporarily read-only. */ }
  }
  function trimSessionMemory() {
    void work.clearCache().catch(() => {});
    void work.clearCodeCaches({}).catch(() => {});
  }
  function hasVisibleChildWindow() {
    return (
      !!window &&
      !window.isDestroyed() &&
      window.getChildWindows().some((child) => !child.isDestroyed() && child.isVisible())
    );
  }
  function canAutoUnloadNow() {
    return (
      autoUnloadHidden &&
      !quitting &&
      !!window &&
      !window.isDestroyed() &&
      !window.isVisible() &&
      !hasVisibleChildWindow()
    );
  }
  function scheduleAutoUnload() {
    clearAutoUnloadTimer();
    if (!canAutoUnloadNow()) return;
    const epoch = autoUnloadEpoch;
    const isCurrent = () => epoch === autoUnloadEpoch && canAutoUnloadNow();
    autoUnloadTimer = setTimeout(async () => {
      autoUnloadTimer = null;
      if (!isCurrent()) return;
      try {
        let probeTimeout;
        const hasDraft = await Promise.race([
          window.webContents.executeJavaScript(
            `(() => {
              const composer = document.querySelector("#cli-message-input");
              if (composer && "value" in composer && String(composer.value || "").trim().length > 0) return true;
              return !!document.querySelector('[data-unsaved-draft="true"]');
            })()`,
            true,
          ),
          new Promise((_, reject) => {
            probeTimeout = setTimeout(() => reject(new Error("draft probe timed out")), 2000);
          }),
        ]).finally(() => clearTimeout(probeTimeout));
        if (hasDraft || !isCurrent()) return;
      } catch {
        // Fail safe: keep the workspace alive if draft state cannot be checked.
        return;
      }
      if (isCurrent()) {
        try {
          await foreground?.unload({ silent: true, guard: isCurrent });
        } catch {
          // Non-fatal; workspace lifecycle handles unexpected exits separately.
        }
      }
    }, AUTO_UNLOAD_IDLE_MS);
    autoUnloadTimer.unref();
  }
  if (quitting) return;
  foreground = workspaceController({
    isQuitting: () => quitting,
    launch: async () => {
      const token = randomBytes(32).toString("hex");
      const web = await startChild(
        p.node,
        [path.join(p.scripts, "web.cjs")],
        { cwd: p.web, env: { ...webEnv, AGENT_KIT_WEB_SESSION: token } },
        children,
        (child) => foreground.exited(child),
      );
      return {
        child: web.child,
        origin: "http://127.0.0.1:" + web.port,
        token,
      };
    },
    reveal: () => {
      clearAutoUnloadTimer();
      window?.show();
      window?.focus();
    },
    destroy: () => {
      clearAutoUnloadTimer();
      destroyWindows();
      trimSessionMemory();
    },
    confirm: async () => {
      const { response } = await dialog.showMessageBox({
        type: "question",
        message: copy().unloadQuestion,
        detail: copy().unloadDetail,
        buttons: [copy().cancel, copy().unload],
        defaultId: 0,
        cancelId: 0,
      });
      return response === 1;
    },
    reportExit: () => showError(new Error(copy().workspaceExit)),
    mount: async ({ origin: ui, token }) => {
      const view = new BrowserWindow({
        title: "pooka",
        width: 1320,
        height: 860,
        minWidth: 720,
        minHeight: 520,
        ...(process.platform === "darwin" ? {
          titleBarStyle: "hiddenInset",
          trafficLightPosition: { x: 14, y: 13 },
        } : {}),
        webPreferences: {
          session: work,
          preload: path.join(__dirname, "preload.cjs"),
          additionalArguments: ["--agent-kit-api-port=" + api.port],
          sandbox: true,
          contextIsolation: true,
          nodeIntegration: false,
        },
      });
      window = view;
      registerWorkspaceView(view.webContents, ui, data, (settings) => {
        if (settings.locale !== locale) {
          locale = settings.locale;
          updateTrayMenu();
        }
      });
      registerApprovedExport(view, { origin: ui, token, profile: data, dialog, copy });
      registerApiKeys(view.webContents, ui, apiKeys);
      registerExtensionSecrets(view.webContents, ui, extensionSecrets);
      registerWorkspaceFolders(view, { origin: ui, dialog, shell });
      registerArtifactFrames(view, { origin: ui });
      view.webContents.on("will-navigate", (event, url) => {
        if (new URL(url).origin !== ui) event.preventDefault();
      });
      view.webContents.setWindowOpenHandler(({ url }) => {
        if (isLocalDocument(url, ui)) {
          void openDocument(require("electron"), view, work, token, url, copy().preview, () => {
            if (canAutoUnloadNow()) scheduleAutoUnload();
          });
        } else if (/^https?:\/\//i.test(url) && new URL(url).origin !== ui) {
          dialog
            .showMessageBox(view, {
              message: copy().browserQuestion,
              detail: url,
              buttons: [copy().cancel, copy().open],
              cancelId: 0,
            })
            .then(({ response }) => {
              if (response === 1 && !quitting && !view.isDestroyed())
                void shell.openExternal(url).catch(showError);
            });
        }
        return { action: "deny" };
      });
      view.on("show", clearAutoUnloadTimer);
      view.on("close", (e) => {
        if (!quitting) {
          e.preventDefault();
          view.hide();
          trimSessionMemory();
          scheduleAutoUnload();
        }
      });
      await work.cookies.set({ url: ui, name: "pooka_locale", value: locale, path: "/" });
      await view.loadURL(ui + "/chat");
    },
  });
  // macOS recolors *Template images for the menu bar; other platforms show the color mark.
  tray = new Tray(path.join(__dirname, process.platform === "darwin" ? "trayTemplate.png" : "tray.png"));
  tray.setToolTip("pooka");
  const installedVersion = app.getVersion();
  const installedTag = `v${installedVersion}`;
  const installer = installers[`${process.platform}-${process.arch}`];
  let checkingForUpdates = false;

  async function checkForUpdates() {
    if (checkingForUpdates || quitting) return;
    checkingForUpdates = true;
    updateTrayMenu();
    try {
      const update = await checkDesktopUpdate(installedTag, installer);
      if (quitting) return;
      const messages = copy();
      if (!update) {
        await dialog.showMessageBox({
          message: messages.noUpdate,
          detail: messages.installedVersion.replace("{version}", installedVersion),
        });
        return;
      }
      const { response } = await dialog.showMessageBox({
        message: messages.updateAvailable.replace("{version}", update.version),
        detail: messages.installedVersion.replace("{version}", installedVersion),
        buttons: [messages.cancel, messages.downloadUpdate],
        defaultId: 1,
        cancelId: 0,
      });
      if (response === 1 && !quitting) await shell.openExternal(update.url);
    } catch {
      if (!quitting) await dialog.showMessageBox({ type: "error", message: copy().updateCheckFailed });
    } finally {
      checkingForUpdates = false;
      if (!quitting) updateTrayMenu();
    }
  }

  function updateTrayMenu() {
    tray.setContextMenu(
      Menu.buildFromTemplate([
        { id: "open-chat", label: copy().trayOpen, click: show },
        {
          id: "unload-workspace",
          label: copy().trayUnload,
          click: () => {
            clearAutoUnloadTimer();
            foreground
              .unload()
              .then(() => {
                if (canAutoUnloadNow()) scheduleAutoUnload();
              })
              .catch(showError);
          },
        },
        {
          id: "auto-unload-workspace",
          label: copy().trayAutoUnload,
          type: "checkbox",
          checked: autoUnloadHidden,
          click: (item) => {
            saveAutoUnloadPref(item.checked);
            if (!item.checked) clearAutoUnloadTimer();
            else if (canAutoUnloadNow()) scheduleAutoUnload();
          },
        },
        {
          label: copy().trayLogin,
          type: "checkbox",
          checked: app.getLoginItemSettings().openAtLogin,
          enabled: app.isPackaged,
          click: (item) =>
            app.setLoginItemSettings({ openAtLogin: item.checked }),
        },
        {
          id: "check-for-updates",
          label: copy().trayCheckUpdates,
          visible: !!installer && app.isPackaged && isStableTag(installedTag),
          enabled: !checkingForUpdates,
          click: () => void checkForUpdates().catch(showError),
        },
        { label: copy().trayQuit, click: () => app.quit() },
      ]),
    );
  }
  updateTrayMenu();
  tray.on("click", show);
  await show();
}

// The single-instance lock belongs to the profile, including during an upgrade.
const profile = profilePath(
  app.getPath("appData"),
  app.commandLine.getSwitchValue("user-data-dir"),
);
fs.mkdirSync(profile, { recursive: true, mode: 0o700 });
app.setPath("userData", profile);
if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on("window-all-closed", () => {});
  app.on("second-instance", show);
  app.on("activate", show);
  app.on("before-quit", () => {
    quitting = true;
    foreground?.quit();
    stopChildren();
  });
  app
    .whenReady()
    .then(start)
    .catch((err) => {
      quitting = true;
      stopChildren();
      dialog.showErrorBox(copy().startupError, errorMessage(err));
      app.quit();
    });
}
