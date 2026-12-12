const fs = require("node:fs");
const path = require("node:path");
const { execFileSync } = require("node:child_process");
const stageVeilkit = require("./stage-veilkit.cjs");
const resolveVeilkitPin = require("./veilkit-pin.cjs");
const { writeBundledSkills } = require("./bundled-skills.cjs");
const here = __dirname;
const root = path.dirname(here);
const veilkitPin = resolveVeilkitPin();
const stage = path.join(here, "stage");
const build = path.join(here, ".release-cache");
const win = process.platform === "win32";
const run = (command, args, options = {}) =>
  execFileSync(command, args, { stdio: "inherit", ...options });
const copy = (from, to) =>
  fs.cpSync(from, to, {
    recursive: true,
    verbatimSymlinks: true,
    filter: (p) =>
      ![".env", "__pycache__"].includes(path.basename(p)) &&
      !path.basename(p).startsWith(".env."),
  });
const backend = path.join(root, "backend");
const web = path.join(root, "frontend");
const pythonVersion = "3.12.12";
const bundleArchify = process.env.POOKA_DESKTOP_BUNDLE_ARCHIFY === "1";
const officeBinary = win ? "officecli.exe" : "officecli";
const nodeBin = path.join(
  here,
  "node_modules",
  "node",
  "bin",
  win ? "node.exe" : "node",
);
const desktopPackage = require("./package.json");
if (!fs.existsSync(nodeBin)) throw Error("Run npm ci in desktop first");
for (const file of [
  ".next/standalone/server.js",
  ".next/required-server-files.json",
  // Built by frontend/scripts/build-artifact-runtime.mjs as part of `npm run build`.
  "public/artifact-runtime/runtime.js",
  "public/artifact-runtime/licenses.txt",
  "public/artifact-runtime/tailwind.json",
]) {
  if (!fs.existsSync(path.join(web, file)))
    throw Error("Run npm run build in frontend first");
}
const nativeImagePackages = fs.globSync(
  ["**/node_modules/sharp", "**/node_modules/@img/sharp-*"],
  { cwd: path.join(web, ".next/standalone") },
);
if (nativeImagePackages.length)
  throw Error("Sharp is present in the standalone frontend. Rebuild it without Sharp.");
for (const tool of [
  "kordoc/extract.mjs",
  officeBinary,
  ...(bundleArchify ? ["archify/bin/archify.mjs"] : []),
]) {
  if (!fs.existsSync(path.join(backend, ".bin", tool)))
    throw Error("Install the pinned document runtimes first: " + tool);
}
fs.rmSync(stage, { recursive: true, force: true });
fs.mkdirSync(stage, { recursive: true });
fs.mkdirSync(build, { recursive: true });
const pyRoot = path.join(build, "cpython");
run("uv", [
  "python",
  "install",
  pythonVersion,
  "--install-dir",
  pyRoot,
  "--no-bin",
]);
const pyDir = fs
  .readdirSync(pyRoot, { withFileTypes: true })
  .find(
    (p) =>
      p.isDirectory() && p.name.startsWith("cpython-" + pythonVersion + "-"),
  );
if (!pyDir) throw Error("Native CPython distribution missing");
copy(path.join(pyRoot, pyDir.name), path.join(stage, "python"));
const interpreter = path.join(
  stage,
  "python",
  win ? "python.exe" : "bin/python3",
);
const requirements = path.join(build, "runtime-requirements.txt");
const extras = (
  process.env.POOKA_DESKTOP_EXTRAS ??
  process.env.AGENT_KIT_DESKTOP_EXTRAS ??
  "korean-ner"
)
  .split(",")
  .map((value) => value.trim())
  .filter(Boolean);
for (const extra of extras) {
  if (!["image-ocr", "korean-ner", "archify-mcp"].includes(extra))
    throw Error("Unknown desktop extra: " + extra);
}
run(
  "uv",
  [
    "export",
    "--project",
    backend,
    "--frozen",
    "--no-dev",
    "--no-emit-project",
    "--no-emit-package",
    "veilkit",
    ...extras.flatMap((extra) => ["--extra", extra]),
    "--output-file",
    requirements,
  ],
  { stdio: ["ignore", "ignore", "inherit"] },
);
const { purelib: target, stdlib, scripts } = JSON.parse(
  execFileSync(
    interpreter,
    ["-I", "-c", "import json, sysconfig; print(json.dumps(sysconfig.get_paths()))"],
    { encoding: "utf8" },
  ),
);
for (const directory of [target, stdlib, scripts]) {
  if (!directory.startsWith(path.join(stage, "python") + path.sep))
    throw Error("Python runtime paths must be isolated in stage");
}
run("uv", [
  "pip",
  "install",
  "--python",
  interpreter,
  "--target",
  target,
  "--require-hashes",
  "-r",
  requirements,
]);
stageVeilkit(stage, interpreter, target, veilkitPin);
const veilkitBuild = JSON.parse(fs.readFileSync(path.join(stage, "veilkit-bundle.json"), "utf8"));
const git = (args) => execFileSync("git", args, {
  cwd: root, encoding: "utf8", stdio: ["ignore", "pipe", "ignore"],
}).trim();
let sourceCommit = null;
if (fs.existsSync(path.join(root, ".git")) && !git(["status", "--porcelain"])) {
  sourceCommit = git(["rev-parse", "HEAD"]);
}
fs.writeFileSync(path.join(stage, "desktop-release.json"), JSON.stringify({
  app_version: desktopPackage.version,
  veilkit_version: veilkitPin.version,
  veilkit_commit: veilkitBuild.commit,
  veilkit_sha256: veilkitBuild.sha256,
  source_commit: sourceCommit,
}) + "\n");
// Release builds may carry usage-statistics IDs; test and development builds have none.
const analyticsFile = path.join(stage, "analytics.json");
const analyticsId = process.env.POOKA_ANALYTICS_MEASUREMENT_ID;
const analyticsSecret = process.env.POOKA_ANALYTICS_API_SECRET;
if (analyticsId && analyticsSecret) {
  if (!/^G-[A-Z0-9]{4,15}$/.test(analyticsId) || !/^[A-Za-z0-9_-]{8,64}$/.test(analyticsSecret)) {
    throw new Error("POOKA_ANALYTICS_MEASUREMENT_ID or POOKA_ANALYTICS_API_SECRET is malformed");
  }
  fs.writeFileSync(analyticsFile, JSON.stringify({ measurement_id: analyticsId, api_secret: analyticsSecret }) + "\n",
    { mode: 0o600 });
} else {
  fs.rmSync(analyticsFile, { force: true });
}
fs.rmSync(path.join(stdlib, "ensurepip"), { recursive: true, force: true });
for (const entry of fs.readdirSync(target)) {
  if (entry === "pip" || /^pip-.*\.dist-info$/.test(entry))
    fs.rmSync(path.join(target, entry), { recursive: true, force: true });
}
if (fs.existsSync(scripts)) {
  for (const entry of fs.readdirSync(scripts)) {
    if (/^pip(?:3(?:\.\d+)?)?(?:\.exe|-script\.py)?$/.test(entry))
      fs.rmSync(path.join(scripts, entry));
  }
}
for (const directory of [scripts, path.join(target, "bin"), path.join(target, "Scripts")]) {
  for (const entry of ["onnxruntime_test", "onnxruntime_test.exe", "onnxruntime_test-script.py"]) {
    fs.rmSync(path.join(directory, entry), { force: true });
  }
}
fs.rmSync(path.join(target, "onnxruntime", "tools", "onnxruntime_test.py"), { force: true });
for (const entry of [
  "app",
  "cli",
  "pipeline",
  "skills",
  "alembic",
  "alembic.ini",
  ...(bundleArchify ? [".bin/archify"] : []),
  ".bin/kordoc",
  ".bin/" + officeBinary,
])
  copy(path.join(backend, entry), path.join(stage, "backend", entry));
copy(
  fs.realpathSync(path.join(web, "node_modules/playwright-core")),
  path.join(stage, "backend/node_modules/playwright-core"),
);
copy(path.join(web, ".next/standalone"), path.join(stage, "web"));
copy(path.join(web, ".next/static"), path.join(stage, "web/.next/static"));
copy(path.join(web, "public"), path.join(stage, "web/public"));
copy(nodeBin, path.join(stage, win ? "node.exe" : "node"));
for (const entry of ["THIRD_PARTY_NOTICES.md", "LICENSE"])
  copy(path.join(root, entry), path.join(stage, entry));
for (const entry of ["sidecar.py", "web.cjs"])
  copy(path.join(here, entry), path.join(stage, entry));
// The Windows Node binary package does not ship this notice.
const nodeVersion = require("./package.json").devDependencies.node;
const nodeLicense = path.join(here, "notices", `node-v${nodeVersion}-LICENSE`);
copy(nodeLicense, path.join(stage, "NODE-LICENSE"));

for (const family of ["bricolage-grotesque", "geist-mono"]) {
  copy(
    path.join(web, "node_modules", "@fontsource-variable", family, "LICENSE"),
    path.join(stage, "notices", "fonts", family + ".txt"),
  );
}
copy(path.join(here, "notices", "pretendard-v1.3.9-LICENSE"),
  path.join(stage, "notices", "fonts", "pretendard.txt"));

for (const pkg of ["presets", "preset-sheets-core"]) {
  copy(
    path.join(web, "node_modules", "@univerjs", pkg, "LICENSE"),
    path.join(stage, "notices", "univer", pkg + ".txt"),
  );
}

writeBundledSkills(stage, { bundleArchify });

if (extras.includes("korean-ner")) {
  const model = path.join(stage, "korean-ner");
  const modelSource = process.env.POOKA_DESKTOP_NER_SOURCE;
  if (modelSource) {
    fs.mkdirSync(model);
    for (const name of ["manifest.json", "config.json", "model.onnx", "model-card.md", "tokenizer.json"]) {
      const input = path.resolve(modelSource, name);
      if (!fs.lstatSync(input).isFile()) throw Error(`NER source requires a regular file: ${name}`);
      fs.copyFileSync(input, path.join(model, name));
    }
  }
  run(interpreter, [
    "-B", "-c",
    "import sys; from pathlib import Path; from app.services.protected_runtime.ner_bundle import install_bundle; install_bundle(Path(sys.argv[1]))",
    model,
  ], {
    cwd: path.join(stage, "backend"),
    env: { ...process.env, PYTHONNOUSERSITE: "1", PYTHONPATH: "" },
  });
}


run(interpreter, ["-B", path.join(here, "verify_bundle.py"), stage], {
  cwd: path.join(stage, "backend"),
  env: {
    ...process.env,
    PYTHONNOUSERSITE: "1",
    PYTHONPATH: "",
    ENVIRONMENT: "local",
    DEBUG: "false",
    AI_MODEL: "cli",
  },
});
