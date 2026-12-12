const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

// electron-builder packages only build.files; a module main.cjs loads but the list misses
// makes the installed app fail at start.
test("every local module the app loads is packaged", () => {
  const files = new Set(require("./package.json").build.files);
  const seen = new Set();
  const queue = ["main.cjs", "preload.cjs"];
  while (queue.length) {
    const file = queue.shift();
    if (seen.has(file)) continue;
    seen.add(file);
    const full = path.join(__dirname, file);
    if (!fs.existsSync(full) || !fs.statSync(full).isFile() || !file.endsWith(".cjs")) continue;
    const source = fs.readFileSync(full, "utf8");
    for (const match of source.matchAll(/require\("\.\/([^"]+)"\)/g)) queue.push(match[1]);
  }
  const missing = [...seen].filter((f) => fs.existsSync(path.join(__dirname, f)) && !files.has(f));
  assert.deepEqual(missing, []);
});
