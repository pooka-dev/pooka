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
  baseSize: 12,
  chatLineHeight: 145,
  paneOrder: [],
  paneWidths: {},
};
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
  baseSize: 16,
  chatLineHeight: 160,
  paneOrder: ["files", "document", "preview", "sources"],
  paneWidths: { document: 720, sources: 360 },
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
    JSON.stringify({ density: "comfortable", roomWidth: "narrow", chatFont: "systemSerif", chatSize: 15 }),
  );
  assert.deepEqual(app.read(), {
    ...defaults,
    density: 40,
    roomWidth: 200,
    readingWidth: 960,
    uiFont: "systemSerif",
    baseSize: 15,
  });
  for (const malformed of ["{", "null", "[]"]) {
    fs.writeFileSync(target, malformed);
    assert.throws(() => app.read(), /Could not read/);
  }
  fs.writeFileSync(
    target,
    JSON.stringify({ density: "unknown", roomWidth: "wide", darkTheme: "removed-theme" }),
  );
  assert.deepEqual(app.read(), { ...defaults, roomWidth: 288, baseSize: 13 });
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
    { ...selected, uiFont: "https://example.com/font" },
    { ...selected, baseSize: 10 },
    { ...selected, baseSize: 21 },
    { ...selected, baseSize: 12.5 },
    { ...selected, name: "draft" },
  ]) {
    assert.throws(() => app.write(invalid), /Invalid workspace view/);
  }
  assert.deepEqual(app.read(), selected);
});

test("legacy per-area text sizes and separate fonts migrate onto the single base size and app font", (t) => {
  const profile = profileFor(t);
  const target = path.join(profile, "workspace-view.json");
  const app = workspace(profile);
  // A legacy chatSize above the 20px cap clamps baseSize to 20 and raises uiScale proportionally.
  fs.writeFileSync(target, JSON.stringify({ ...selected, baseSize: undefined, uiScale: 100, chatSize: 28 }));
  assert.deepEqual(
    { baseSize: app.read().baseSize, uiScale: app.read().uiScale },
    { baseSize: 20, uiScale: 140 },
  );
  fs.writeFileSync(target, JSON.stringify({ ...selected, baseSize: undefined, chatSize: 10 }));
  assert.equal(app.read().baseSize, 11);
  // Out-of-range stored baseSize clamps to the nearest bound instead of falling back to chatSize or 13px.
  fs.writeFileSync(target, JSON.stringify({ baseSize: 21 }));
  assert.equal(app.read().baseSize, 20);
  fs.writeFileSync(target, JSON.stringify({ baseSize: 10, chatSize: 18 }));
  assert.equal(app.read().baseSize, 11);
  fs.writeFileSync(target, JSON.stringify({ uiFont: "app", composerFont: "Courier New" }));
  assert.deepEqual(app.read(), { ...defaults, uiFont: "Courier New", baseSize: 13 });
  // A profile saved before any text size setting keeps the 13px chat it showed.
  fs.writeFileSync(target, JSON.stringify({ locale: "ko" }));
  assert.deepEqual(app.read(), { ...defaults, locale: "ko", baseSize: 13 });
  fs.writeFileSync(target, JSON.stringify({ ...selected, baseSize: undefined, chatSize: "  " }));
  assert.equal(app.read().baseSize, 13);
  fs.writeFileSync(target, JSON.stringify({ ...selected, baseSize: "bad", chatSize: 16 }));
  assert.equal(app.read().baseSize, 16);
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

test("a profile saved before movable panes reads the default order and drops invalid pane values", (t) => {
  const profile = profileFor(t);
  const previous = Object.fromEntries(Object.entries(selected).filter(([key]) => !key.startsWith("pane")));
  fs.writeFileSync(path.join(profile, "workspace-view.json"), JSON.stringify(previous));
  assert.deepEqual(workspace(profile).read(), { ...previous, paneOrder: [], paneWidths: {} });

  fs.writeFileSync(path.join(profile, "workspace-view.json"), JSON.stringify({
    ...previous,
    paneOrder: ["document", "unknown", "document", "files"],
    paneWidths: { document: 9999, share: "400", bogus: 500, rating: null },
  }));
  const read = workspace(profile).read();
  assert.deepEqual(read.paneOrder, ["document", "files"]);
  assert.deepEqual(read.paneWidths, { document: 960, share: 400 });
});

test("saving rejects pane order or widths outside the known panes and ranges", (t) => {
  const view = workspace(profileFor(t));
  for (const change of [
    { paneOrder: ["document", "document"] },
    { paneOrder: ["unknown"] },
    { paneOrder: "document" },
    { paneWidths: { document: 100 } },
    { paneWidths: { preview: 500 } },
    { paneWidths: [] },
  ]) {
    assert.throws(() => view.write({ ...defaults, theme: "system", ...change }), /Invalid workspace view/);
  }
});
