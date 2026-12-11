import { buildReactArtifactDocument } from "./document";
import { compileReactArtifact, type ReactCompileResult } from "./compile";

const BASE = "/artifact-runtime";

let assets: Promise<{ runtime: string; licenses: string; tailwind: Record<string, string> }> | null = null;

function loadAssets() {
  assets ??= (async () => {
    const [runtime, licenses, tailwind] = await Promise.all([
      fetch(`${BASE}/runtime.js`).then((r) => (r.ok ? r.text() : Promise.reject(new Error("runtime")))),
      fetch(`${BASE}/licenses.txt`).then((r) => (r.ok ? r.text() : "")),
      fetch(`${BASE}/tailwind.json`).then((r) =>
        r.ok ? (r.json() as Promise<Record<string, string>>) : Promise.reject(new Error("tailwind")),
      ),
    ]);
    return { runtime, licenses, tailwind };
  })();
  assets.catch(() => {
    assets = null;
  });
  return assets;
}

async function tailwindCss(sources: Record<string, string>, candidates: string[]): Promise<string> {
  const { compile } = await import("tailwindcss");
  const compiler = await compile('@import "tailwindcss";', {
    base: "/",
    loadStylesheet: async (id: string) => {
      const file = id === "tailwindcss" ? "index.css" : id.replace(/^\.\//, "").replace(/^tailwindcss\//, "");
      const content = sources[file];
      if (content === undefined) throw new Error(`stylesheet ${id}`);
      return { path: file, base: "/", content };
    },
  });
  return compiler.build(candidates);
}

export type PreparedArtifact =
  | { ok: true; document: string }
  | { ok: false; reason: Exclude<ReactCompileResult, { ok: true }>["reason"] | "runtime"; detail: string };

/** Compiles a React artifact and builds its offline document; `withLicenses` for exported files. */
export async function prepareReactArtifact(source: string, withLicenses = false): Promise<PreparedArtifact> {
  const compiled = compileReactArtifact(source);
  if (!compiled.ok) return compiled;
  try {
    const { runtime, licenses, tailwind } = await loadAssets();
    const css = await tailwindCss(tailwind, compiled.candidates);
    return {
      ok: true,
      document: buildReactArtifactDocument({
        code: compiled.code,
        css,
        runtime,
        licenses: withLicenses ? licenses : undefined,
      }),
    };
  } catch {
    return { ok: false, reason: "runtime", detail: "" };
  }
}
