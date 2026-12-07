import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const rootDir = path.resolve(__dirname, "../../..");

describe("single-base typography contract", () => {
  it("anchors the four semantic type roles on --pooka-base-size without area overrides", () => {
    const css = readFileSync(path.join(rootDir, "src/app/globals.css"), "utf8");
    expect(css).toContain("--pooka-base-size: 0.75rem;");
    expect(css).toContain("--text-body: var(--pooka-base-size);");
    expect(css).toContain("--text-meta: max(0.6875rem, calc(var(--pooka-base-size) - 0.0625rem));");
    expect(css).toContain("--text-heading: calc(var(--pooka-base-size) + 0.125rem);");
    expect(css).toContain("--text-title: calc(var(--pooka-base-size) + 0.25rem);");
    expect(css).not.toContain("[data-text-area");
  });

  it("uses semantic type roles rather than raw text sizes in shared UI primitives", () => {
    const uiDir = path.join(rootDir, "src/components/ui");
    const rawSize = /\btext-(?:xs|sm|base|lg|xl|[2-9]xl)\b|text-\[\d+(?:\.\d+)?(?:px|rem|em)\]/;
    const offenders: string[] = [];

    for (const file of readdirSync(uiDir)) {
      if (!file.endsWith(".tsx") || file.endsWith(".test.tsx")) continue;
      const source = readFileSync(path.join(uiDir, file), "utf8");
      if (rawSize.test(source)) offenders.push(file);
    }

    expect(offenders).toEqual([]);
  });
});
