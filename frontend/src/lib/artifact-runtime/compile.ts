import { transform } from "sucrase";

/** Module names a React artifact may import (PD-64). Sub-paths are not allowed. */
export const ARTIFACT_MODULES = [
  "react",
  "react/jsx-runtime",
  "react-dom",
  "react-dom/client",
  "recharts",
  "lucide-react",
] as const;

export type ReactCompileResult =
  | { ok: true; code: string; candidates: string[] }
  | { ok: false; reason: "syntax" | "unsupported" | "default-export"; detail: string };

const REQUIRE = /\brequire\((["'])([^"']+)\1\)/g;
// Unused imports disappear from the compiled code, so the source is checked as well.
const IMPORT_FROM = /\b(?:import|export)\s+(?:[^'"`;]*?\s+from\s+)?(["'])([^"']+)\1/g;

/** Turns a React artifact's JSX into code the bundled runtime can run, outside the frame. */
export function compileReactArtifact(source: string): ReactCompileResult {
  let code: string;
  try {
    code = transform(source, {
      transforms: ["jsx", "imports", "typescript"],
      jsxRuntime: "automatic",
      production: true,
    }).code;
  } catch (error) {
    return { ok: false, reason: "syntax", detail: error instanceof Error ? error.message : String(error) };
  }
  for (const match of [...source.matchAll(IMPORT_FROM), ...code.matchAll(REQUIRE)]) {
    const name = match[2] ?? "";
    if (!(ARTIFACT_MODULES as readonly string[]).includes(name)) {
      return { ok: false, reason: "unsupported", detail: name };
    }
  }
  const defaults = source.match(/\bexport\s+default\b/g)?.length ?? 0;
  if (defaults !== 1) return { ok: false, reason: "default-export", detail: String(defaults) };
  return { ok: true, code, candidates: classCandidates(source) };
}

/** Every word inside string literals: Tailwind builds only the ones that are real classes. */
export function classCandidates(source: string): string[] {
  const words = new Set<string>();
  for (const literal of source.match(/(["'`])(?:\\.|(?!\1)[^\\])*\1/g) ?? []) {
    for (const word of literal.slice(1, -1).split(/\s+/)) if (word) words.add(word);
  }
  return [...words];
}
