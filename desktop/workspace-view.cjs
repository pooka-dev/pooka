const fs = require("node:fs");
const path = require("node:path");
const { randomUUID } = require("node:crypto");

const densities = new Set(["compact", "standard", "comfortable"]);
const roomWidths = new Set(["narrow", "standard", "wide"]);
const readingWidths = new Set(["focused", "standard", "full"]);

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
  return {
    density: densities.has(stored?.density) ? stored.density : "standard",
    roomWidth: roomWidths.has(stored?.roomWidth)
      ? stored.roomWidth
      : "standard",
    readingWidth: readingWidths.has(stored?.readingWidth)
      ? stored.readingWidth
      : "standard",
  };
}

function writeWorkspaceView(profile, view) {
  if (
    !densities.has(view?.density) ||
    !roomWidths.has(view?.roomWidth) ||
    !readingWidths.has(view?.readingWidth) ||
    Object.keys(view).length !== 3
  ) {
    throw new TypeError("Invalid workspace view");
  }
  const target = path.join(profile, "workspace-view.json");
  const temp = target + "." + randomUUID();
  // Writes from this app's single main process finish in IPC order. A reader
  // can only see the old or the new settings, including during renderer retirement.
  try {
    const json = JSON.stringify({
      density: view.density,
      roomWidth: view.roomWidth,
      readingWidth: view.readingWidth,
    });
    fs.writeFileSync(temp, json, { mode: 0o600, flag: "wx" });
    fs.renameSync(temp, target);
  } catch {
    fs.rmSync(temp, { force: true });
    throw new Error("Could not save workspace view");
  }
}

function registerWorkspaceView(contents, origin, profile) {
  // Register on this workspace's WebContents only. Preview windows have a
  // separate WebContents, and disposing the workspace removes its handlers.
  function requireWorkspace(event) {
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
  contents.ipc.handle("pooka:get-workspace-view", (event) => {
    requireWorkspace(event);
    return readWorkspaceView(profile);
  });
  contents.ipc.handle("pooka:set-workspace-view", (event, view) => {
    requireWorkspace(event);
    writeWorkspaceView(profile, view);
  });
}

module.exports = { registerWorkspaceView };
