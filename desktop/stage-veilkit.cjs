const { createHash } = require("node:crypto");
const { execFileSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const resolveVeilkitPin = require("./veilkit-pin.cjs");

function moduleDigest(directory) {
  const files = fs.readdirSync(directory, { recursive: true })
    .filter((name) => name.endsWith(".py"))
    .map((name) => name.split(path.sep).join("/"))
    .sort();
  const digest = createHash("sha256");
  for (const name of files) {
    digest.update(name + "\0").update(fs.readFileSync(path.join(directory, name))).update("\0");
  }
  return digest.digest("hex");
}

module.exports = function stageVeilkit(stage, python, target, pin = resolveVeilkitPin()) {
  const override = process.env.POOKA_VEILKIT_SOURCE;
  const localSource = override && fs.statSync(override, { throwIfNoEntry: false })?.isDirectory();
  if (pin.localOnly && !localSource) {
    throw Error("The experimental VeilKit pin requires POOKA_VEILKIT_SOURCE to name a local Git directory");
  }
  const repository = override ? (localSource ? path.resolve(override) : override) : pin.repository;
  const sourceKind = localSource ? "local-git" : override ? "git-override" : "pinned-repository";
  const providedSha256 = process.env.POOKA_VEILKIT_EXPECTED_SHA256;
  if (pin.sha256 && providedSha256 !== undefined && pin.sha256 !== providedSha256) {
    throw Error("VeilKit lock and supplied wheel checksums differ");
  }
  const expectedSha256 = pin.sha256 ?? providedSha256;
  if ((expectedSha256 !== undefined || pin.localOnly) && !/^[a-f0-9]{64}$/.test(expectedSha256 ?? "")) {
    throw Error("The expected VeilKit wheel SHA-256 must be 64 lowercase hex characters");
  }
  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), "pooka-veilkit-"));
  try {
    const source = path.join(scratch, "source");
    const output = path.join(scratch, "wheel");
    execFileSync("git", ["init", "--quiet", source]);
    const git = (...args) => execFileSync("git", ["-C", source, ...args], { encoding: "utf8" });
    git("fetch", "--quiet", "--depth=1", repository, pin.commit);
    git("-c", "core.autocrlf=false", "checkout", "--quiet", "--detach", "FETCH_HEAD");
    if (git("rev-parse", "HEAD").trim() !== pin.commit) throw Error("VeilKit source does not match its pin");
    const constraints = path.join(scratch, "build-constraints.txt");
    if (pin.buildSetuptools) fs.writeFileSync(constraints, `setuptools==${pin.buildSetuptools}\n`);
    execFileSync("uv", ["build", ...(pin.localOnly && pin.officeKnownValues ? ["--offline"] : []),
      ...(pin.buildSetuptools ? ["--build-constraints", constraints] : []),
      "--wheel", "--python", python, "--out-dir", output,
      path.join(source, "packages", "veilkit")], {
      stdio: "inherit",
      env: { ...process.env, SOURCE_DATE_EPOCH: git("show", "-s", "--format=%ct", "HEAD").trim() },
    });

    const name = `veilkit-${pin.version}-py3-none-any.whl`;
    const wheel = path.join(output, name);
    const sha256 = createHash("sha256").update(fs.readFileSync(wheel)).digest("hex");
    if (expectedSha256 !== undefined && sha256 !== expectedSha256) {
      throw Error(`VeilKit wheel SHA-256 does not match the expected value: ${sha256}`);
    }
    execFileSync("uv", ["pip", "install", ...(pin.localOnly && pin.officeKnownValues ? ["--offline"] : []),
      "--python", python, "--target", target, "--no-deps", wheel], {
      stdio: "inherit",
    });
    if (pin.moduleSha256 && moduleDigest(path.join(target, "veilkit")) !== pin.moduleSha256) {
      throw Error("VeilKit Python modules do not match the pinned SHA-256");
    }
    const distInfo = `veilkit-${pin.version}.dist-info`;
    // uv records the temporary wheel URL. Keep the provenance in the bundle manifest instead.
    const directUrl = `${distInfo}/direct_url.json`;
    fs.rmSync(path.join(target, directUrl), { force: true });
    const record = path.join(target, distInfo, "RECORD");
    const rows = fs.readFileSync(record, "utf8").split("\n");
    const installedRows = rows.filter((row) => !row.startsWith(`${directUrl},`));
    if (installedRows.length !== rows.length) fs.writeFileSync(record, installedRows.join("\n"));
    fs.writeFileSync(path.join(stage, "veilkit-bundle.json"),
      JSON.stringify({ ...pin, sourceKind, wheel: name, sha256 }, null, 2) + "\n");
  } finally {
    fs.rmSync(scratch, { recursive: true, force: true });
  }
};
