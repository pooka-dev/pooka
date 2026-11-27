const fs = require("node:fs");
const path = require("node:path");
const { randomUUID } = require("node:crypto");

const { fields, isValue, readValues } = require("./workspace-view-values.cjs");

function readWorkspaceView(profile) {
  let stored;
  try {
    stored = JSON.parse(
      fs.readFileSync(path.join(profile, "workspace-view.json"), "utf8"),
    );
    if (!stored || typeof stored !== "object" || Array.isArray(stored)) {
      throw new TypeError("Invalid workspace view settings");
    }
  } catch (error) {
    if (error.code !== "ENOENT") {
      throw new Error("Could not read workspace view");
    }
  }
  const view = readValues(stored);
  // A missing theme lets the renderer migrate a same-origin legacy theme once.
  if (!isValue("theme", stored?.theme)) delete view.theme;
  return view;
}

function writeWorkspaceView(profile, view) {
  if (
    !view ||
    typeof view !== "object" ||
    Object.keys(view).length !== fields.length ||
    fields.some((key) => !Object.hasOwn(view, key) || !isValue(key, view[key]))
  ) {
    throw new TypeError("Invalid workspace view");
  }
  const target = path.join(profile, "workspace-view.json");
  const temp = target + "." + randomUUID();
  // Writes from this app's single main process finish in IPC order. A reader
  // can only see the old or the new settings, including during renderer retirement.
  try {
    const json = JSON.stringify(Object.fromEntries(fields.map((key) => [key, view[key]])), null, 2) + "\n";
    fs.writeFileSync(temp, json, { mode: 0o600, flag: "wx" });
    fs.renameSync(temp, target);
  } catch {
    fs.rmSync(temp, { force: true });
    throw new Error("Could not save workspace view");
  }
}

function requireWorkspace(contents, origin, event) {
    const frame = event.senderFrame;
    if (!frame || event.sender !== contents || frame !== contents.mainFrame) {
      throw new Error("Workspace window required");
    }
    const url = new URL(frame.url);
    if (
      url.protocol !== "http:" ||
      url.origin !== origin ||
      url.pathname.startsWith("/api/")
    ) {
      throw new Error("Workspace page required");
    }
}

function registerWorkspaceView(contents, origin, profile, onSave) {
  // Preview windows have separate WebContents. Retiring the app view drops its handlers.
  contents.ipc.handle("pooka:get-workspace-view", (event) => {
    requireWorkspace(contents, origin, event);
    return readWorkspaceView(profile);
  });
  contents.ipc.handle("pooka:set-workspace-view", (event, view) => {
    requireWorkspace(contents, origin, event);
    writeWorkspaceView(profile, view);
    onSave?.(view);
  });
}

module.exports = { readWorkspaceView, registerWorkspaceView, requireWorkspace };
