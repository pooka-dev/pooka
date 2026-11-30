const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { test } = require("node:test");
const resolvePin = require("./veilkit-pin.cjs");
const stageVeilkit = require("./stage-veilkit.cjs");

const release = require("./veilkit-lock.json");
const candidate = resolvePin("na-qualification");

test("the stable selector is independent of the qualification wheels", () => {
  const selection = process.env.POOKA_VEILKIT_PIN;
  delete process.env.POOKA_VEILKIT_PIN;
  try {
    assert.deepEqual(resolvePin(), release);
  } finally {
    if (selection !== undefined) process.env.POOKA_VEILKIT_PIN = selection;
  }
  assert.equal(release.version, "0.1.1");
  assert.notEqual(candidate.commit, release.commit);
  assert.match(candidate.sha256, /^[a-f0-9]{64}$/);
  assert.equal(candidate.localOnly, true);
  assert.match(release.moduleSha256, /^[a-f0-9]{64}$/);
  assert.equal(release.officeKnownValues, true);
  assert.equal(resolvePin("qualification").version, "0.1.1rc2");
});

test("staging rejects wheel substitutions and selects by commit", {
  skip: !process.env.POOKA_VEILKIT_SOURCE || !process.env.POOKA_VEILKIT_TEST_PYTHON,
}, () => {
  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), "pooka-veilkit-pin-"));
  const previous = process.env.POOKA_VEILKIT_EXPECTED_SHA256;
  const python = process.env.POOKA_VEILKIT_TEST_PYTHON;
  try {
    process.env.POOKA_VEILKIT_EXPECTED_SHA256 = candidate.sha256;
    assert.throws(() => stageVeilkit(scratch, python, scratch, release), /SHA-256 does not match/);
    assert.equal(fs.existsSync(path.join(scratch, "veilkit-bundle.json")), false);

    process.env.POOKA_VEILKIT_EXPECTED_SHA256 = "0".repeat(64);
    assert.throws(() => stageVeilkit(scratch, python, scratch, candidate), /checksums differ/);
    assert.throws(
      () => stageVeilkit(scratch, python, scratch, { ...candidate, sha256: "0".repeat(64) }),
      /SHA-256 does not match/,
    );
    assert.equal(fs.existsSync(path.join(scratch, "veilkit")), false);
    delete process.env.POOKA_VEILKIT_EXPECTED_SHA256;
    stageVeilkit(scratch, python, scratch, candidate);
    const metadata = JSON.parse(fs.readFileSync(path.join(scratch, "veilkit-bundle.json")));
    assert.equal(metadata.commit, candidate.commit);
    assert.equal(metadata.sha256, candidate.sha256);
    assert.equal(fs.existsSync(path.join(scratch, "veilkit", "known_values.py")), true);
  } finally {
    if (previous === undefined) delete process.env.POOKA_VEILKIT_EXPECTED_SHA256;
    else process.env.POOKA_VEILKIT_EXPECTED_SHA256 = previous;
    fs.rmSync(scratch, { recursive: true, force: true });
  }
});
