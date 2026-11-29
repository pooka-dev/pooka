const { createHash } = require("node:crypto");
const { execFileSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const pin = require("./veilkit-lock.json");

module.exports = function stageVeilkit(stage, python, target) {
  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), "pooka-veilkit-"));
  try {
    const source = path.join(scratch, "source");
    const output = path.join(scratch, "wheel");
    const repository = process.env.POOKA_VEILKIT_SOURCE ?? pin.repository;
    execFileSync("git", ["init", "--quiet", source]);
    const git = (...args) => execFileSync("git", ["-C", source, ...args], { encoding: "utf8" });
    git("fetch", "--quiet", "--depth=1", repository, pin.commit);
    git("checkout", "--quiet", "--detach", "FETCH_HEAD");
    if (git("rev-parse", "HEAD").trim() !== pin.commit) throw Error("VeilKit source does not match its pin");
    execFileSync("uv", ["build", "--wheel", "--python", python, "--out-dir", output,
      path.join(source, "packages", "veilkit")], {
      stdio: "inherit",
      env: { ...process.env, SOURCE_DATE_EPOCH: git("show", "-s", "--format=%ct", "HEAD").trim() },
    });

    const name = `veilkit-${pin.version}-py3-none-any.whl`;
    const wheel = path.join(output, name);
    const sha256 = createHash("sha256").update(fs.readFileSync(wheel)).digest("hex");
    execFileSync("uv", ["pip", "install", "--python", python, "--target", target, "--no-deps", wheel], {
      stdio: "inherit",
    });
    fs.writeFileSync(path.join(stage, "veilkit-bundle.json"),
      JSON.stringify({ ...pin, wheel: name, sha256 }, null, 2) + "\n");
  } finally {
    fs.rmSync(scratch, { recursive: true, force: true });
  }
};
