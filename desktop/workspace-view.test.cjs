const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { registerWorkspaceView } = require("./workspace-view.cjs");

const defaults = {
  locale: "en",
  density: 32,
  roomWidth: 240,
  previewWidth: 640,
  filesWidth: 232,
  sidebarCollapsed: false,
  readingWidth: 960,
  readingFullWidth: false,
  darkTheme: "default",
  accent: "default",
  uiScale: 100,
  uiFont: "app",
  chatFont: "app",
  composerFont: "app",
  chatSize: 12,
  chatLineHeight: 145,
  composerSize: 11,
  roomListSize: 12,
  fileListSize: 12,
  panelSize: 12,
  widgetSize: 12,
  statusSize: 12,
  codeSize: 12,
};
// A profile written before the smaller defaults keeps its chat and composer text.
const earlier = { chatSize: 13, composerSize: 12 };
const selected = {
  locale: "ko",
  density: 27,
  roomWidth: 287,
  previewWidth: 536,
  filesWidth: 266,
  sidebarCollapsed: true,
  readingWidth: 735,
  readingFullWidth: false,
  accent: "#174a63",
  theme: "dark",
  darkTheme: "catppuccin-mocha",
  uiScale: 123,
  uiFont: "Helvetica Neue",
  chatFont: "systemSerif",
  composerFont: "Courier New",
  chatSize: 19,
  chatLineHeight: 160,
  composerSize: 14,
  roomListSize: 13,
  fileListSize: 11,
  panelSize: 15,
  widgetSize: 16,
  statusSize: 13,
  codeSize: 18,
};

function profileFor(t) {
  const profile = fs.mkdtempSync(
    path.join(os.tmpdir(), "pooka-workspace-view-"),
  );
  t.after(() => fs.rmSync(profile, { recursive: true, force: true }));
  return profile;
}

function workspace(profile, origin = "http://127.0.0.1:3900") {
  const handlers = new Map();
  const mainFrame = { url: origin + "/chat" };
  const sender = {
    mainFrame,
    ipc: { handle: (name, fn) => handlers.set(name, fn) },
  };
  registerWorkspaceView(sender, origin, profile);
  const event = { senderFrame: mainFrame, sender };
  return {
    event,
    read: (source = event) => handlers.get("pooka:get-workspace-view")(source),
    write: (value, source = event) =>
      handlers.get("pooka:set-workspace-view")(source, value),
  };
}

test("a new workspace origin and an app restart restore the profile's last view", (t) => {
  const profile = profileFor(t);
  const first = workspace(profile);
  assert.deepEqual(first.read(), defaults);
  first.write({
    ...defaults,
    theme: "light",
    density: 40,
    roomWidth: 200,
    readingFullWidth: true,
  });
  first.write(selected);
  const second = workspace(profile, "http://127.0.0.1:6712");
  assert.deepEqual(second.read(), selected);
  assert.deepEqual(workspace(profileFor(t)).read(), defaults);
  second.write({ ...defaults, theme: "system" });
  assert.deepEqual(workspace(profile).read(), { ...defaults, theme: "system" });
});

test("legacy settings migrate per field and malformed JSON is reported", (t) => {
  const profile = profileFor(t);
  const target = path.join(profile, "workspace-view.json");
  const app = workspace(profile);
  fs.writeFileSync(
    target,
    JSON.stringify({ density: "comfortable", roomWidth: "narrow", chatFont: "systemSerif" }),
  );
  assert.deepEqual(app.read(), {
    ...defaults,
    ...earlier,
    density: 40,
    roomWidth: 200,
    readingWidth: 960,
    chatFont: "systemSerif",
  });
  for (const malformed of ["{", "null", "[]"]) {
    fs.writeFileSync(target, malformed);
    assert.throws(() => app.read(), /Could not read/);
  }
  fs.writeFileSync(
    target,
    JSON.stringify({ density: "unknown", roomWidth: "wide", darkTheme: "removed-theme" }),
  );
  assert.deepEqual(app.read(), { ...defaults, ...earlier, roomWidth: 288 });
  app.write(selected);
  for (const invalid of [
    null,
    [],
    {},
    { density: "compact" },
    { ...selected, roomWidth: 12 },
    { ...selected, previewWidth: 761 },
    { ...selected, filesWidth: 191 },
    { ...selected, darkTheme: "constructor" },
    { ...selected, locale: "fr" },
    { ...selected, darkTheme: "removed-theme" },
    { ...selected, readingWidth: "narrow" },
    { ...selected, uiScale: "200" },
    { ...selected, chatFont: "https://example.com/font" },
    { ...selected, composerFont: "https://example.com/font" },
    { ...selected, composerSize: 9 },
    { ...selected, roomListSize: 21 },
    { ...selected, statusSize: 10.5 },
    { ...selected, name: "draft" },
  ]) {
    assert.throws(() => app.write(invalid), /Invalid workspace view/);
  }
  assert.deepEqual(app.read(), selected);
});

test("a profile saved before the composer had its own size keeps the text it showed", (t) => {
  const profile = profileFor(t);
  const target = path.join(profile, "workspace-view.json");
  const app = workspace(profile);
  const { composerSize: _composer, roomListSize: _rooms, ...saved } = { ...selected, chatSize: 18 };
  fs.writeFileSync(target, JSON.stringify(saved));
  assert.deepEqual(app.read(), { ...saved, composerSize: 12, roomListSize: defaults.roomListSize });
  fs.writeFileSync(target, JSON.stringify({ ...saved, chatSize: 10 }));
  assert.equal(app.read().composerSize, 10);
  fs.writeFileSync(target, JSON.stringify({ locale: "ko" }));
  assert.deepEqual(app.read(), { ...defaults, ...earlier, locale: "ko" });
});

test("an unwritable destination reports the failure and discards the temporary file", (t) => {
  const profile = profileFor(t);
  fs.mkdirSync(path.join(profile, "workspace-view.json"));
  const app = workspace(profile);
  assert.throws(() => app.write(selected), /Could not save/);
  assert.throws(() => app.read(), /Could not read/);
  assert.deepEqual(fs.readdirSync(profile), ["workspace-view.json"]);
});

test("only the active app window's own frame and origin may access workspace settings", (t) => {
  const profile = profileFor(t);
  const app = workspace(profile);
  const preview = workspace(profile);
  const iframe = {
    senderFrame: { url: app.event.senderFrame.url },
    sender: app.event.sender,
  };
  for (const event of [
    iframe,
    preview.event,
    { ...app.event, senderFrame: null },
  ]) {
    assert.throws(() => app.read(event));
    assert.throws(() => app.write(selected, event));
  }
  for (const url of [
    "http://127.0.0.1:3901/chat",
    "about:blank",
    "blob:http://127.0.0.1:3900/fixture",
    "http://127.0.0.1:3900/api/files/fixture",
  ]) {
    app.event.senderFrame.url = url;
    assert.throws(() => app.read());
    assert.throws(() => app.write(selected));
  }
  assert.deepEqual(preview.read(), defaults);
});
