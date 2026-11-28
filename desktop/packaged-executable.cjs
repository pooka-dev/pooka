const path = require("node:path");

function packagedExecutable(executable) {
  const override =
    executable ?? process.env.POOKA_SMOKE_EXECUTABLE ?? process.env.AGENT_KIT_SMOKE_EXECUTABLE;
  if (override) return path.resolve(override);
  const out = path.join(__dirname, "dist");
  if (process.platform === "win32") return path.join(out, "win-unpacked", "pooka.exe");
  const mac = process.arch === "arm64" ? "mac-arm64" : "mac";
  return path.join(out, mac, "pooka.app", "Contents", "MacOS", "pooka");
}

module.exports = { packagedExecutable };
