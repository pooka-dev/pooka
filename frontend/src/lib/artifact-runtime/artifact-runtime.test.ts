import { describe, expect, it } from "vitest";
import {
  ARTIFACT_CSP,
  artifactErrorText,
  buildHtmlArtifactDocument,
  buildReactArtifactDocument,
  classCandidates,
  compileReactArtifact,
} from "./index";

const APP = `import { useState } from "react";
import { BarChart, Bar } from "recharts";
import { TrendingUp } from "lucide-react";
export default function App() {
  const [n, setN] = useState(0);
  return <div className="p-4 text-blue-600"><TrendingUp /><button onClick={() => setN(n + 1)}>{n}</button><BarChart width={100} height={50} data={[]}><Bar dataKey="v" /></BarChart></div>;
}`;

describe("compileReactArtifact", () => {
  it("turns JSX into code for the bundled runtime", () => {
    const result = compileReactArtifact(APP);
    expect(result.ok).toBe(true);
    if (!result.ok) return;
    expect(result.code).toContain('require("react/jsx-runtime")');
    expect(result.code).not.toContain("<div");
    expect(result.candidates).toEqual(expect.arrayContaining(["p-4", "text-blue-600"]));
  });

  it("refuses libraries outside the bundle, including sub-paths", () => {
    expect(compileReactArtifact(`import _ from "lodash";\nexport default () => null;`)).toEqual({
      ok: false,
      reason: "unsupported",
      detail: "lodash",
    });
    expect(
      compileReactArtifact(`import X from "lucide-react/icons/x";\nexport default () => <X />;`),
    ).toMatchObject({ ok: false, reason: "unsupported", detail: "lucide-react/icons/x" });
  });

  it("needs exactly one default export", () => {
    expect(compileReactArtifact("export function A() { return null; }")).toMatchObject({
      ok: false,
      reason: "default-export",
    });
    expect(
      compileReactArtifact("export default function A() { return null; }\nexport default 1;"),
    ).toMatchObject({ ok: false });
  });

  it("reports a syntax error instead of running", () => {
    expect(compileReactArtifact("export default function A( { return <div>")).toMatchObject({
      ok: false,
      reason: "syntax",
    });
  });
});

describe("artifact documents", () => {
  it("puts the offline policy before anything an HTML artifact contains", () => {
    const source = `<script>fetch("https://example.com")</script><head><title>t</title></head>`;
    const doc = buildHtmlArtifactDocument(source);
    expect(doc.indexOf("Content-Security-Policy")).toBeLessThan(doc.indexOf("<script>fetch"));
    expect(doc.startsWith('<meta http-equiv="Content-Security-Policy"')).toBe(true);
  });

  it("keeps a doctype first and the policy right after it", () => {
    const doc = buildHtmlArtifactDocument("<!DOCTYPE html><html><body>hi</body></html>");
    expect(doc.startsWith("<!DOCTYPE html><meta http-equiv=\"Content-Security-Policy\"")).toBe(true);
  });

  it("blocks every request the frame could make", () => {
    expect(ARTIFACT_CSP).toContain("default-src 'none'");
    expect(ARTIFACT_CSP).toContain("connect-src 'none'");
    expect(ARTIFACT_CSP).not.toMatch(/unsafe-eval|https?:|\*/);
  });

  it("builds a React document with the policy first and closing tags escaped", () => {
    const doc = buildReactArtifactDocument({
      code: 'exports.default = function(){ return "</script>"; };',
      css: ".p-4{padding:1rem}",
      runtime: "window.__pookaModules = {};",
      licenses: "react MIT --> end",
    });
    const policy = doc.indexOf("Content-Security-Policy");
    expect(policy).toBeGreaterThan(-1);
    expect(policy).toBeLessThan(doc.indexOf("<script>"));
    expect(doc).not.toContain('return "</script>"');
    expect(doc).not.toContain("MIT --> end");
    expect(doc.startsWith("<!doctype html>")).toBe(true);
    expect(doc.indexOf('<meta charset="utf-8">')).toBeLessThan(1024);
    expect(doc.trimEnd().endsWith("-->")).toBe(true);
  });
});

describe("artifactErrorText", () => {
  it("keeps one plain line of at most 200 characters", () => {
    expect(artifactErrorText("boom\nstack line")).toBe("boom");
    expect(artifactErrorText("a\u0007b")).toBe("ab");
    expect(artifactErrorText("x".repeat(300))).toHaveLength(201);
    expect(artifactErrorText(undefined)).toBe("");
    expect(artifactErrorText("safe\u202Eeman\u2028hidden line")).toBe("safeeman");
    expect(artifactErrorText("a\u200Bb")).toBe("ab");
  });
});

describe("classCandidates", () => {
  it("collects words from string literals only", () => {
    expect(classCandidates(`const a = "p-4 flex"; const b = 'm-2'; const c = 3;`).sort()).toEqual(
      ["flex", "m-2", "p-4"],
    );
  });
});
