const assert = require("node:assert/strict");
const childProcess = require("node:child_process");
const { createHash } = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const { version: appVersion } = require("./package.json");

const MANIFEST = "bundled-skills.json";
const skill = (id) => `backend/skills/${id}/SKILL.md`;
const readJson = (file) => JSON.parse(fs.readFileSync(file, "utf8"));
const pookaSource = "https://github.com/pooka-dev/pooka";

const diagramExamples = {
  architecture: "web-app.architecture.json",
  workflow: "agent-tool-call.workflow.json",
  sequence: "cache-miss-request.sequence.json",
  dataflow: "product-analytics.dataflow.json",
  lifecycle: "deployment-release.lifecycle.json",
  erd: "orders.erd.json",
  class: "payments.class.json",
  tree: "payment-platform.tree.json",
  timeline: "payment-incident.timeline.json",
  waterfall: "checkout-request.waterfall.json",
};

function bundledSkills(root, { bundleArchify = true } = {}) {
  const win = process.platform === "win32";
  const node = win ? "node.exe" : "node";
  const office = `backend/.bin/${win ? "officecli.exe" : "officecli"}`;
  const archify = "backend/.bin/archify";
  const kordoc = "backend/.bin/kordoc";
  const kordocPackage = `${kordoc}/node_modules/kordoc`;
  const bundleRoot = fs.realpathSync(root);

  function bundledFile(relative) {
    const file = fs.realpathSync(path.join(bundleRoot, relative));
    const stat = fs.statSync(file);
    assert.ok(
      file.startsWith(bundleRoot + path.sep) && stat.isFile() && stat.size > 0,
      `Expected a nonempty resource inside the bundle: ${relative}`,
    );
    return file;
  }

  function packageInventory(relative) {
    const directory = fs.realpathSync(path.join(bundleRoot, relative));
    assert.ok(
      directory.startsWith(bundleRoot + path.sep),
      `Package outside bundle: ${relative}`,
    );
    // Disk images can decompose a Korean filename while preserving all its bytes.
    // Use the directory entry to read the file and its NFC name for the manifest.
    const files = new Map();
    for (const entry of fs.readdirSync(directory, { recursive: true, withFileTypes: true })) {
      if (!entry.isFile()) continue;
      const actualPath = path.join(entry.parentPath, entry.name);
      const name = path.relative(directory, actualPath).split(path.sep).join("/").normalize("NFC");
      assert.ok(!files.has(name), `Duplicate normalized runtime path: ${name}`);
      files.set(name, actualPath);
    }
    assert.ok(files.size > 0, `Empty runtime package: ${relative}`);
    const contents = createHash("sha256");
    for (const file of [...files.keys()].sort()) {
      contents.update(file).update("\0");
      contents.update(createHash("sha256").update(fs.readFileSync(files.get(file))).digest());
    }
    return {
      directory: relative,
      fileCount: files.size,
      contentsSha256: contents.digest("hex"),
    };
  }

  function archifySkill() {
    const version = readJson(bundledFile(`${archify}/package.json`)).version;
    assert.equal(version, "3.3.0", "Archify skill release must match the package");
    return {
      id: "archify",
      provider: "tt-a1i/archify (adapted by pooka)",
      version,
      license: "Apache-2.0",
      source: {
        repository: "https://github.com/tt-a1i/archify",
        revision: "af3aaf3c3676",
      },
      appTools: ["diagram_reference", "diagram", "diagram_source"],
      instructions: [skill("archify")],
      runtime: {
        name: "Archify",
        version,
        distribution: "bundled",
        inventory: packageInventory(archify),
        files: [
          node,
          `${archify}/bin/archify.mjs`,
          `${archify}/package.json`,
          `${archify}/assets/template.html`,
          `${archify}/schemas/common.schema.json`,
          `${archify}/renderers/shared/svg-export.mjs`,
          `${archify}/renderers/shared/utils.mjs`,
          ...Object.entries(diagramExamples).flatMap(([type, example]) => [
            `${archify}/schemas/${type}.schema.json`,
            `${archify}/examples/${example}`,
            `${archify}/renderers/${type}/render-${type}.mjs`,
          ]),
        ],
      },
      notices: [
        "backend/skills/ARCHIFY-LICENSE",
        "backend/skills/ARCHIFY-NOTICE",
        `${archify}/LICENSE`,
        `${archify}/LICENSE-MIT`,
        `${archify}/NOTICE`,
        `${archify}/THIRD_PARTY_NOTICES.md`,
        `${archify}/assets/JetBrainsMono-OFL.txt`,
      ],
    };
  }

  if (!bundleArchify) {
    assert.equal(
      fs.lstatSync(path.join(bundleRoot, archify), { throwIfNoEntry: false }),
      undefined,
      "Archify runtime must be absent when disabled",
    );
  }

  const officeVersion = childProcess
    .execFileSync(bundledFile(office), ["--version"], {
      cwd: bundleRoot,
      encoding: "utf8",
      // OfficeCLI replaces its own binary with an unverified download unless updates are off.
      env: {
        OFFICECLI_SKIP_UPDATE: "1",
        OFFICECLI_NO_AUTO_INSTALL: "1",
        OFFICECLI_NO_AUTO_RESIDENT: "1",
        DOTNET_CLI_TELEMETRY_OPTOUT: "1",
        ...(win ? { SystemRoot: process.env.SystemRoot } : {}),
      },
      timeout: 5000,
    })
    .trim();
  assert.equal(
    officeVersion,
    "1.0.163",
    "OfficeCLI skill release must match the executable",
  );
  const kordocVersion = readJson(
    bundledFile(`${kordocPackage}/package.json`),
  ).version;
  const expectedKordoc = readJson(bundledFile(`${kordoc}/package-lock.json`))
    .packages[""].dependencies.kordoc;
  assert.equal(
    kordocVersion,
    expectedKordoc,
    "kordoc runtime must match the lockfile",
  );
  const kordocNotices = fs
    .readdirSync(path.join(bundleRoot, kordocPackage, "THIRD_PARTY"))
    .sort()
    .map((file) => `${kordocPackage}/THIRD_PARTY/${file}`);
  assert.ok(kordocNotices.length > 0, "kordoc third-party notices are missing");

  const skills = [
    {
      id: "officecli",
      provider: "iOfficeAI/OfficeCLI",
      version: officeVersion,
      license: "Apache-2.0",
      source: {
        repository: "https://github.com/iOfficeAI/OfficeCLI",
        revision: "fecece3ee",
      },
      appTools: ["office", "office_files", "show_document"],
      instructions: [
        "officecli",
        "officecli-academic-paper",
        "officecli-data-dashboard",
        "officecli-docx",
        "officecli-financial-model",
        "officecli-pitch-deck",
        "officecli-pptx",
        "officecli-word-form",
        "officecli-xlsx",
      ].map(skill),
      runtime: {
        name: "OfficeCLI",
        version: officeVersion,
        distribution: "bundled",
        files: [office],
      },
      notices: [
        "backend/skills/OFFICECLI-LICENSE",
        "backend/skills/OFFICECLI-NOTICE",
      ],
    },
    ...(bundleArchify ? [archifySkill()] : []),
    {
      id: "kordoc",
      provider: "pooka",
      version: appVersion,
      license: "MIT",
      source: { repository: pookaSource, path: "backend/skills/kordoc" },
      appTools: [],
      integration: "HWP/HWPX attachment extraction",
      instructions: [skill("kordoc")],
      runtime: {
        name: "kordoc",
        version: kordocVersion,
        distribution: "bundled",
        source: "https://github.com/chrisryugj/kordoc",
        inventory: packageInventory(kordoc),
        files: [
          node,
          `${kordoc}/extract.mjs`,
          `${kordocPackage}/package.json`,
          `${kordocPackage}/dist/index.js`,
        ],
      },
      notices: [
        "LICENSE",
        `${kordocPackage}/LICENSE`,
        `${kordocPackage}/NOTICE`,
        ...kordocNotices,
      ],
    },
    {
      id: "ego-browser",
      provider: "pooka",
      version: appVersion,
      license: "MIT",
      source: { repository: pookaSource, path: "backend/skills/ego-browser" },
      appTools: [],
      integration: "Room web monitoring",
      appFiles: [
        "backend/app/services/monitoring/read-page.mjs",
        "backend/app/services/monitoring/inspect-page.mjs",
        "backend/app/services/monitoring/chrome-client.mjs",
        "backend/app/services/monitoring/chrome-host.mjs",
      ],
      instructions: [skill("ego-browser")],
      runtime: {
        name: "ego lite",
        command: "ego-browser",
        distribution: "user-installed",
        source: "https://lite.ego.app/",
      },
      notices: ["LICENSE"],
    },
  ];

  for (const entry of skills) {
    for (const file of [
      ...entry.instructions,
      ...entry.notices,
      ...(entry.appFiles ?? []),
      ...(entry.runtime.files ?? []),
    ]) {
      bundledFile(file);
    }
  }
  bundledFile("THIRD_PARTY_NOTICES.md");
  return { schemaVersion: 1, skills };
}

function writeBundledSkills(root, options) {
  const manifest = bundledSkills(root, options);
  fs.writeFileSync(
    path.join(root, MANIFEST),
    JSON.stringify(manifest, null, 2) + "\n",
  );
}

function verifyBundledSkills(root) {
  const manifest = readJson(path.join(root, MANIFEST));
  const bundleArchify = manifest.skills.some((entry) => entry.id === "archify");
  assert.deepEqual(manifest, bundledSkills(root, { bundleArchify }));
}

module.exports = { writeBundledSkills, verifyBundledSkills };
