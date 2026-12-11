const test = require("node:test");
const assert = require("node:assert/strict");
const {
  findHaltableFrame,
  isArtifactFrameName,
  isArtifactRequest,
  registerArtifactFrames,
  rememberArtifactFrame,
} = require("./artifact-frames.cjs");

const NAME = "pooka-artifact-123e4567-e89b-42d3-a456-426614174000";
const ORIGIN = "http://127.0.0.1:3000";

function contentsWith(frames) {
  const main = { name: "", origin: ORIGIN, osProcessId: 10, url: ORIGIN + "/ko/chat" };
  main.framesInSubtree = [main, ...frames];
  const handlers = {};
  const listeners = {};
  const sent = [];
  return {
    mainFrame: main,
    ipc: { handle: (channel, fn) => (handlers[channel] = fn) },
    on: (event, fn) => (listeners[event] = fn),
    focusedFrame: null,
    send: (channel) => sent.push(channel),
    handlers,
    listeners,
    sent,
  };
}

test("only frames the panel named are artifact frames", () => {
  assert.equal(isArtifactFrameName(NAME), true);
  assert.equal(isArtifactFrameName("pooka-artifact-x"), false);
  assert.equal(isArtifactFrameName(undefined), false);
  assert.equal(isArtifactRequest({ frame: { name: NAME } }), true);
  assert.equal(isArtifactRequest({ frame: { name: "" } }), false);
  assert.equal(isArtifactRequest({ frame: null }), false);
});

test("a halt ends only the named opaque frame in its own process", () => {
  const artifact = { name: NAME, origin: "null", osProcessId: 22 };
  const contents = contentsWith([artifact]);
  assert.equal(findHaltableFrame(contents, NAME), artifact);
  assert.equal(findHaltableFrame(contents, "other"), null);
  assert.equal(findHaltableFrame(contentsWith([{ ...artifact, origin: ORIGIN }]), NAME), null);
  assert.equal(findHaltableFrame(contentsWith([{ ...artifact, osProcessId: 10 }]), NAME), null);
});

test("the halt channel requires the workspace page and kills only that process", () => {
  const artifact = { name: NAME, origin: "null", osProcessId: 22 };
  const contents = contentsWith([artifact]);
  const killed = [];
  registerArtifactFrames({ webContents: contents }, { origin: ORIGIN, kill: (pid) => killed.push(pid) });
  const handle = contents.handlers["pooka:halt-artifact-frame"];
  const event = { sender: contents, senderFrame: contents.mainFrame };
  assert.equal(handle(event, NAME), true);
  assert.deepEqual(killed, [22]);
  assert.throws(() => handle({ sender: contents, senderFrame: artifact }, NAME));
  assert.equal(handle(event, "pooka-artifact-nope"), false);
});

test("F6 inside an artifact is sent back as a focus escape; elsewhere it is left alone", () => {
  const artifact = { name: NAME, origin: "null", osProcessId: 22, frameTreeNodeId: 7, parent: null };
  const contents = contentsWith([artifact]);
  registerArtifactFrames({ webContents: contents }, { origin: ORIGIN });
  let prevented = false;
  const press = (key) =>
    contents.listeners["before-input-event"]({ preventDefault: () => (prevented = true) }, { type: "keyDown", key });
  press("F6");
  assert.equal(prevented, false);
  contents.focusedFrame = artifact;
  press("F6");
  assert.equal(prevented, true);
  assert.deepEqual(contents.sent, ["pooka:artifact-escape"]);
  prevented = false;
  press("F5");
  assert.equal(prevented, false);
});

test("a frame that renames itself or nests another frame is still an artifact frame", () => {
  const frame = { name: NAME, frameTreeNodeId: 41, parent: { name: "", frameTreeNodeId: 1, parent: null } };
  rememberArtifactFrame(frame);
  frame.name = "";
  assert.equal(isArtifactRequest({ frame }), true);
  const nested = { name: "x", frameTreeNodeId: 42, parent: frame };
  assert.equal(isArtifactRequest({ frame: nested }), true);
  assert.equal(isArtifactRequest({ frame: { name: "", frameTreeNodeId: 43, parent: null } }), false);
});

test("frames an artifact nests are not remembered on their own", () => {
  const main = { name: "", frameTreeNodeId: 1, parent: null };
  const nestedName = "pooka-artifact-00000000-0000-4000-8000-000000000001";
  const artifact = { name: NAME, frameTreeNodeId: 61, parent: main };
  const nested = { name: nestedName, frameTreeNodeId: 62, parent: artifact };
  rememberArtifactFrame(nested, main);
  nested.name = "";
  artifact.name = "";
  // Not remembered, yet still blocked while its parent is a remembered artifact frame.
  rememberArtifactFrame({ ...artifact, name: NAME }, main);
  assert.equal(isArtifactRequest({ frame: nested }), true);
});

test("a renamed artifact frame can still be halted by the name the panel gave it", () => {
  const artifact = { name: NAME, origin: "null", osProcessId: 22, frameTreeNodeId: 51, parent: null };
  rememberArtifactFrame(artifact);
  artifact.name = "renamed";
  const contents = contentsWith([artifact]);
  assert.equal(findHaltableFrame(contents, NAME), artifact);
});
