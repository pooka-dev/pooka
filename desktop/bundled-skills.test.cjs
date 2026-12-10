const assert = require("node:assert/strict");
const childProcess = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { test } = require("node:test");
const {
  writeBundledSkills,
  verifyBundledSkills,
} = require("./bundled-skills.cjs");

const archify = "backend/.bin/archify";
const kordoc = "backend/.bin/kordoc";
const kordocPackage = `${kordoc}/node_modules/kordoc`;
const commonSchema = `${archify}/schemas/common.schema.json`;
const svgExporter = `${archify}/renderers/shared/svg-export.mjs`;
const sharedUtils = `${archify}/renderers/shared/utils.mjs`;
const importedHelper = `${archify}/renderers/shared/cli.mjs`;
const sampleDocument = `${archify}/examples/orders.erd.json`;
const kordocDependency = `${kordoc}/node_modules/jszip/lib/index.js`;
const bundledNotice = `${kordocPackage}/THIRD_PARTY/one.LICENSE`;
const kordocChunk = `${kordocPackage}/dist/chunk-WBYMDKAB.js`;

function fixture(t) {
  const root = fs.realpathSync(
    fs.mkdtempSync(path.join(os.tmpdir(), "pooka-bundled-skills-")),
  );
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));

  const win = process.platform === "win32";
  const office = `backend/.bin/${win ? "officecli.exe" : "officecli"}`;
  t.mock.method(childProcess, "execFileSync", (command, args, options) => {
    assert.equal(command, fs.realpathSync(path.join(root, office)));
    assert.deepEqual(args, ["--version"]);
    assert.equal(options.env.OFFICECLI_SKIP_UPDATE, "1");
    assert.equal(options.env.OFFICECLI_NO_AUTO_INSTALL, "1");
    return "1.0.163\n";
  });

  function write(file, value = "fixture") {
    const target = path.join(root, file);
    fs.mkdirSync(path.dirname(target), { recursive: true });
    fs.writeFileSync(target, value);
  }

  fs.cpSync(
    path.join(__dirname, "../backend/skills"),
    path.join(root, "backend/skills"),
    {
      recursive: true,
    },
  );
  for (const file of [
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
    "backend/app/services/monitoring/read-page.mjs",
    "backend/app/services/monitoring/inspect-page.mjs",
    "backend/app/services/monitoring/chrome-client.mjs",
    "backend/app/services/monitoring/chrome-host.mjs",
    office,
    win ? "node.exe" : "node",
    commonSchema,
    svgExporter,
    sharedUtils,
    importedHelper,
    ...[
      "bin/archify.mjs",
      "assets/template.html",
      "assets/JetBrainsMono-OFL.txt",
      "LICENSE",
      "LICENSE-MIT",
      "NOTICE",
      "THIRD_PARTY_NOTICES.md",
    ].map((file) => `${archify}/${file}`),
    `${kordoc}/extract.mjs`,
    `${kordocPackage}/dist/index.js`,
    kordocChunk,
    `${kordocPackage}/LICENSE`,
    `${kordocPackage}/NOTICE`,
    kordocDependency,
    bundledNotice,
    `${kordocPackage}/THIRD_PARTY/another.LICENSE`,
  ]) {
    write(file);
  }
  for (const example of [
    "web-app.architecture",
    "agent-tool-call.workflow",
    "cache-miss-request.sequence",
    "product-analytics.dataflow",
    "deployment-release.lifecycle",
    "orders.erd",
    "payments.class",
    "payment-platform.tree",
    "payment-incident.timeline",
    "checkout-request.waterfall",
  ]) {
    const type = example.split(".").at(-1);
    write(`${archify}/examples/${example}.json`);
    write(`${archify}/schemas/${type}.schema.json`);
    write(`${archify}/renderers/${type}/render-${type}.mjs`);
  }
  write(`${archify}/package.json`, '{"version":"3.3.0"}');
  write(`${kordocPackage}/package.json`, '{"version":"4.25.14"}');
  write(
    `${kordoc}/package-lock.json`,
    '{"packages":{"":{"dependencies":{"kordoc":"4.25.14"}}}}',
  );
  return root;
}

test("the staged manifest identifies supported app tools and the user-installed browser", (t) => {
  const root = fixture(t);
  writeBundledSkills(root);
  verifyBundledSkills(root);
  const { skills } = JSON.parse(
    fs.readFileSync(path.join(root, "bundled-skills.json"), "utf8"),
  );
  const byId = Object.fromEntries(skills.map((entry) => [entry.id, entry]));
  assert.deepEqual(byId.officecli.appTools, [
    "office",
    "office_files",
    "show_document",
  ]);
  assert.deepEqual(byId.archify.appTools, [
    "diagram_reference",
    "diagram",
    "diagram_source",
  ]);
  assert.ok(byId.archify.runtime.files.includes(commonSchema));
  assert.equal(byId["ego-browser"].runtime.distribution, "user-installed");
});

test("staging and packaged verification reject missing diagram resources", (t) => {
  const root = fixture(t);
  writeBundledSkills(root);
  for (const file of [commonSchema, sampleDocument, svgExporter, sharedUtils]) {
    const target = path.join(root, file);
    fs.rmSync(target);
    const missingFile = { code: "ENOENT", path: target };
    assert.throws(() => writeBundledSkills(root), missingFile);
    assert.throws(() => verifyBundledSkills(root), missingFile);
    fs.writeFileSync(target, "fixture");
  }
});

test("an explicitly disabled Archify runtime is omitted and must stay absent", (t) => {
  const root = fixture(t);
  const runtime = path.join(root, archify);
  assert.throws(
    () => writeBundledSkills(root, { bundleArchify: false }),
    /Archify runtime must be absent/,
  );
  fs.rmSync(runtime, { recursive: true });
  assert.throws(() => writeBundledSkills(root), { code: "ENOENT" });
  writeBundledSkills(root, { bundleArchify: false });
  verifyBundledSkills(root);

  const { skills } = JSON.parse(
    fs.readFileSync(path.join(root, "bundled-skills.json"), "utf8"),
  );
  assert.deepEqual(skills.map(({ id }) => id), ["officecli", "kordoc", "ego-browser"]);
  fs.mkdirSync(runtime);
  assert.throws(() => verifyBundledSkills(root), /Archify runtime must be absent/);
});

test("packaged verification detects dropped transitive runtime files", (t) => {
  const root = fixture(t);
  writeBundledSkills(root);
  for (const file of [importedHelper, kordocChunk, kordocDependency]) {
    const target = path.join(root, file);
    fs.rmSync(target);
    assert.throws(() => verifyBundledSkills(root), { code: "ERR_ASSERTION" });
    fs.writeFileSync(target, "fixture");
  }
});

test("packaged verification detects the loss of a kordoc notice recorded at staging", (t) => {
  const root = fixture(t);
  writeBundledSkills(root);
  fs.rmSync(path.join(root, bundledNotice));
  assert.throws(() => verifyBundledSkills(root), { code: "ERR_ASSERTION" });
});

test("packaged verification detects changed bytes at a known runtime path", (t) => {
  const root = fixture(t);
  writeBundledSkills(root);
  fs.writeFileSync(path.join(root, importedHelper), "");
  assert.throws(() => verifyBundledSkills(root), { code: "ERR_ASSERTION" });
});

test("DMG filename decomposition preserves the inventory and still detects changed bytes", (t) => {
  const root = fixture(t);
  const dir = path.join(root, kordoc, "templates");
  fs.mkdirSync(dir);
  const composed = "간이기안문_서식.hwpx";
  const decomposed = composed.normalize("NFD");
  // "가" sorts between the raw NFD and NFC names. The canonical name must also govern sorting.
  fs.writeFileSync(path.join(dir, "가.hwpx"), "other fixture");
  fs.writeFileSync(path.join(dir, composed), "document fixture");
  writeBundledSkills(root);
  const temporary = path.join(dir, "renaming.tmp");
  fs.renameSync(path.join(dir, composed), temporary);
  fs.renameSync(temporary, path.join(dir, decomposed));
  verifyBundledSkills(root);
  fs.writeFileSync(path.join(dir, decomposed), "changed");
  assert.throws(() => verifyBundledSkills(root), { code: "ERR_ASSERTION" });
});
