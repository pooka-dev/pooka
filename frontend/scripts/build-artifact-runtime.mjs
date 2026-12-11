// Builds the offline runtime that React artifacts run in (P04, PD-59, PD-64).
// Output goes to public/artifact-runtime/ and is not committed.
import { build } from "esbuild";
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const out = join(root, "public", "artifact-runtime");
mkdirSync(out, { recursive: true });

const entry = `
import * as React from "react";
import * as JsxRuntime from "react/jsx-runtime";
import * as ReactDOM from "react-dom";
import * as ReactDOMClient from "react-dom/client";
import * as Recharts from "recharts";
import * as Lucide from "lucide-react";
window.__pookaModules = {
  "react": React,
  "react/jsx-runtime": JsxRuntime,
  "react-dom": ReactDOM,
  "react-dom/client": ReactDOMClient,
  "recharts": Recharts,
  "lucide-react": Lucide,
};
`;

const result = await build({
  stdin: { contents: entry, resolveDir: root, loader: "js" },
  bundle: true,
  minify: true,
  format: "iife",
  platform: "browser",
  target: "es2020",
  absWorkingDir: root,
  define: { "process.env.NODE_ENV": '"production"' },
  legalComments: "none",
  metafile: true,
  write: false,
  logLevel: "error",
});
const code = result.outputFiles[0].text;
// The frame's policy blocks eval anyway; a dependency that needs it would simply fail there.
if (/\beval\(/.test(code)) throw new Error("artifact runtime must not use eval");
writeFileSync(join(out, "runtime.js"), code);

// License texts of every package that ended up in the bundle.
const packages = new Map();
for (const input of Object.keys(result.metafile.inputs)) {
  // The innermost package owns the file, also for nested node_modules copies.
  const matches = [...input.matchAll(/node_modules\/((?:@[^/]+\/)?[^/]+)\//g)];
  const match = matches.at(-1);
  if (!match) continue;
  const dir = join(root, input.slice(0, match.index + match[0].length).replace(/^\.\//, ""));
  if (packages.has(match[1])) continue;
  if (!existsSync(join(dir, "package.json"))) throw new Error(`artifact runtime package not found: ${dir}`);
  const pkg = JSON.parse(readFileSync(join(dir, "package.json"), "utf8"));
  const file = readdirSync(dir).find((f) => /^licen[cs]e(\.(md|txt))?$/i.test(f));
  packages.set(match[1], {
    version: pkg.version,
    license: pkg.license ?? "UNKNOWN",
    text: file ? readFileSync(join(dir, file), "utf8").trim() : "",
  });
}
const allowed = new Set(["MIT", "ISC", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "0BSD"]);
// SPDX expressions such as "MIT AND ISC" pass only when every listed license is permissive.
const permissive = (expr) =>
  expr
    .replace(/[()]/g, " ")
    .split(/\s+(?:AND|OR)\s+|\s+/)
    .filter(Boolean)
    .every((id) => allowed.has(id));
const refused = [...packages].filter(([, p]) => !permissive(String(p.license)) || !p.text);
if (refused.length) throw new Error(`artifact runtime license not allowed: ${refused.map(([n]) => n).join(", ")}`);
const notices = [...packages]
  .sort(([a], [b]) => a.localeCompare(b))
  .map(([name, p]) => `${name} ${p.version} (${p.license})\n\n${p.text}`)
  .join("\n\n----------------------------------------\n\n");
writeFileSync(join(out, "licenses.txt"), notices + "\n");

// Tailwind CSS sources; the app compiles only the classes an artifact uses.
const tw = join(root, "node_modules", "tailwindcss");
const css = Object.fromEntries(
  ["index.css", "theme.css", "preflight.css", "utilities.css"].map((f) => [f, readFileSync(join(tw, f), "utf8")]),
);
writeFileSync(join(out, "tailwind.json"), JSON.stringify(css));

console.log(
  `artifact runtime: ${(code.length / 1024).toFixed(0)} KiB, ${packages.size} packages, tailwind ${Object.keys(css).length} files`,
);
