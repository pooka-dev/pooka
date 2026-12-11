// Script artifacts run in sandboxed frames named "pooka-artifact-<uuid>" (P04, PD-58).
// Each frame gets its own renderer process (see the IsolateSandboxedIframes switch in main.cjs),
// so a frame that stops answering can be ended without touching the app screen.
const { requireWorkspace } = require("./workspace-view.cjs");

const FRAME_NAME = /^pooka-artifact-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const MAX_REMEMBERED = 2048;

// An artifact can rename itself (window.name), so frames are remembered by their frame-tree id,
// which stays the same across renames and navigations, from the moment they are created.
const artifactNodes = new Map(); // frameTreeNodeId -> panel-given name

function isArtifactFrameName(name) {
  return typeof name === "string" && FRAME_NAME.test(name);
}

function rememberArtifactFrame(frame, mainFrame) {
  if (!frame || !isArtifactFrameName(frame.name)) return;
  // Only frames the app page itself created; frames an artifact nests are caught by their parent.
  if (mainFrame !== undefined && frame.parent !== mainFrame) return;
  if (artifactNodes.size >= MAX_REMEMBERED) artifactNodes.delete(artifactNodes.keys().next().value);
  artifactNodes.set(frame.frameTreeNodeId, frame.name);
}

function isArtifactFrame(frame) {
  for (let f = frame; f; f = f.parent) {
    if (artifactNodes.has(f.frameTreeNodeId) || isArtifactFrameName(f.name)) return true;
  }
  return false;
}

/** True for any request from an artifact frame or a frame inside it; they get no network at all. */
function isArtifactRequest(details) {
  try {
    return isArtifactFrame(details.frame);
  } catch {
    return false;
  }
}

/** The artifact frame to end: given that name at creation, opaque origin, not the app's process. */
function findHaltableFrame(contents, name) {
  if (!isArtifactFrameName(name)) return null;
  const main = contents.mainFrame;
  const frame = main.framesInSubtree.find(
    (f) => f !== main && (artifactNodes.get(f.frameTreeNodeId) === name || f.name === name),
  );
  if (!frame || frame.origin !== "null" || frame.osProcessId === main.osProcessId) return null;
  return frame;
}

function registerArtifactFrames(view, { origin, kill = process.kill }) {
  const contents = view.webContents;
  contents.on("frame-created", (_event, details) => rememberArtifactFrame(details?.frame, contents.mainFrame));
  contents.ipc.handle("pooka:halt-artifact-frame", (event, name) => {
    requireWorkspace(contents, origin, event);
    const frame = findHaltableFrame(contents, name);
    if (!frame) return false;
    try {
      kill(frame.osProcessId, "SIGKILL");
      return true;
    } catch {
      return false;
    }
  });
  // An artifact can swallow every key; F6 inside one brings focus back to the panel.
  contents.on("before-input-event", (event, input) => {
    if (input.type !== "keyDown" || input.key !== "F6" || input.alt || input.control || input.meta) return;
    let focused = null;
    try {
      focused = contents.focusedFrame ?? null;
    } catch {
      focused = null;
    }
    if (!isArtifactFrame(focused)) return;
    event.preventDefault();
    contents.send("pooka:artifact-escape");
  });
}

module.exports = {
  findHaltableFrame,
  isArtifactFrameName,
  isArtifactRequest,
  registerArtifactFrames,
  rememberArtifactFrame,
};
