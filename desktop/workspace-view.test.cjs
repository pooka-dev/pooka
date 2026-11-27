const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { registerWorkspaceView } = require("./workspace-view.cjs");

const defaults = {
  density: "standard",
  roomWidth: "standard",
  readingWidth: "standard",
  uiScale: "100",
  chatFont: "app",
  chatSize: "14",
};
const selected = {
  density: "compact",
  roomWidth: "wide",
  readingWidth: "focused",
  theme: "dark",
  uiScale: "125",
  chatFont: "systemSerif",
  chatSize: "18",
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
    density: "comfortable",
    roomWidth: "narrow",
    readingWidth: "full",
  });
  first.write(selected);
  const second = workspace(profile, "http://127.0.0.1:6712");
  assert.deepEqual(second.read(), selected);
  assert.deepEqual(workspace(profileFor(t)).read(), defaults);
  second.write({ ...defaults, theme: "system" });
  assert.deepEqual(workspace(profile).read(), { ...defaults, theme: "system" });
});

test("old or corrupt settings fall back per field; invalid writes preserve the last view", (t) => {
  const profile = profileFor(t);
  const target = path.join(profile, "workspace-view.json");
  const app = workspace(profile);
  fs.writeFileSync(
    target,
    JSON.stringify({ density: "comfortable", roomWidth: "narrow" }),
  );
  assert.deepEqual(app.read(), {
    ...defaults,
    density: "comfortable",
    roomWidth: "narrow",
    readingWidth: "standard",
  });
  fs.writeFileSync(target, "{");
  assert.deepEqual(app.read(), defaults);
  fs.writeFileSync(
    target,
    JSON.stringify({ density: "unknown", roomWidth: "wide" }),
  );
  assert.deepEqual(app.read(), { ...defaults, roomWidth: "wide" });
  app.write(selected);
  for (const invalid of [
    null,
    [],
    {},
    { density: "compact" },
    { ...selected, roomWidth: 12 },
    { ...selected, readingWidth: "narrow" },
    { ...selected, uiScale: "200" },
    { ...selected, chatFont: "https://example.com/font" },
    { ...selected, name: "draft" },
  ]) {
    assert.throws(() => app.write(invalid), /Invalid workspace view/);
  }
  assert.deepEqual(app.read(), selected);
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
