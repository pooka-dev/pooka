const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const test = require("node:test");
const { saveCopy } = require("./approved-export.cjs");

test("approved copies publish complete bytes and preserve existing names", async (t) => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), "pooka-export-"));
  t.after(() => fs.rm(root, { recursive: true, force: true }));
  const profile = path.join(root, "profile");
  await fs.mkdir(profile);
  const target = path.join(root, "fixture.xlsx");
  const stored = await saveCopy(new Response("approved bytes"), target, profile);
  assert.deepEqual(stored, { path: await fs.realpath(target), cleanupWarning: false });
  assert.equal(await fs.readFile(stored.path, "utf8"), "approved bytes");
  await assert.rejects(saveCopy(new Response("different bytes"), target, profile), { code: "EEXIST" });
  await assert.rejects(saveCopy(new Response("other"), path.join(profile, "fixture.xlsx"), profile));
  assert.equal(await fs.readFile(target, "utf8"), "approved bytes");
  assert.deepEqual((await fs.readdir(root)).sort(), ["fixture.xlsx", "profile"]);
});

test("a published copy still reports its location if removing the temporary link fails", async (t) => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), "pooka-export-cleanup-"));
  const remove = fs.rm;
  t.after(() => remove(root, { recursive: true, force: true }));
  const profile = path.join(root, "profile");
  await fs.mkdir(profile);
  const target = path.join(root, "approved.xlsx");
  t.mock.method(fs, "rm", async (name, options) => {
    if (path.basename(name).startsWith(".pooka-copy-")) throw new Error("Synthetic cleanup error");
    return remove(name, options);
  });
  const saved = await saveCopy(new Response("영구 사본"), target, profile);
  assert.deepEqual(saved, { path: await fs.realpath(target), cleanupWarning: true });
  assert.equal(await fs.readFile(target, "utf8"), "영구 사본");
});
