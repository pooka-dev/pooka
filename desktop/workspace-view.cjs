const fs = require("node:fs");
const path = require("node:path");
const { randomUUID } = require("node:crypto");

const options = {
  density: ["standard", "compact", "comfortable"],
  roomWidth: ["standard", "narrow", "wide"],
  readingWidth: ["standard", "focused", "full"],
  uiScale: ["100", "90", "110", "125", "150"],
  chatFont: ["app", "systemSans", "systemSerif"],
  chatSize: ["14", "12", "16", "18"],
  theme: ["system", "light", "dark"],
};
const fields = Object.entries(options);

function readWorkspaceView(profile) {
  let stored;
  try {
    stored = JSON.parse(
      fs.readFileSync(path.join(profile, "workspace-view.json"), "utf8"),
    );
  } catch (error) {
    // Missing or stale JSON should not block the first render. Report a real
    // storage failure to the workspace controls so the user can retry.
    if (error.code !== "ENOENT" && !(error instanceof SyntaxError)) {
      throw new Error("Could not read workspace view");
    }
  }
  const view = {};
  for (const [key, values] of fields) {
    if (values.includes(stored?.[key])) view[key] = stored[key];
    // A missing theme lets the renderer migrate a same-origin legacy theme once.
    else if (key !== "theme") view[key] = values[0];
  }
  return view;
}

function writeWorkspaceView(profile, view) {
  if (
    !view ||
    typeof view !== "object" ||
    Object.keys(view).length !== fields.length ||
    fields.some(([key, values]) => !Object.hasOwn(view, key) || !values.includes(view[key]))
  ) {
    throw new TypeError("Invalid workspace view");
  }
  const target = path.join(profile, "workspace-view.json");
  const temp = target + "." + randomUUID();
  // Writes from this app's single main process finish in IPC order. A reader
  // can only see the old or the new settings, including during renderer retirement.
  try {
    const json = JSON.stringify(Object.fromEntries(fields.map(([key]) => [key, view[key]])));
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

function registerWorkspaceView(contents, origin, profile) {
  // Preview windows have separate WebContents. Retiring the app view drops its handlers.
  contents.ipc.handle("pooka:get-workspace-view", (event) => {
    requireWorkspace(contents, origin, event);
    return readWorkspaceView(profile);
  });
  contents.ipc.handle("pooka:set-workspace-view", (event, view) => {
    requireWorkspace(contents, origin, event);
    writeWorkspaceView(profile, view);
  });
}

module.exports = { registerWorkspaceView, requireWorkspace };
