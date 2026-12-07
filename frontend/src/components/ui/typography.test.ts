import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const rootDir = path.resolve(__dirname, "../../..");

function walkTsx(target: string): string[] {
  if (!statSync(target).isDirectory()) return [target];
  const results: string[] = [];
  for (const entry of readdirSync(target)) {
    const full = path.join(target, entry);
    if (statSync(full).isDirectory()) {
      results.push(...walkTsx(full));
    } else if (entry.endsWith(".tsx") && !entry.endsWith(".test.tsx")) {
      results.push(full);
    }
  }
  return results;
}

describe("single-base typography contract", () => {
  it("anchors the four semantic type roles on --pooka-base-size without area overrides", () => {
    const css = readFileSync(path.join(rootDir, "src/app/globals.css"), "utf8");
    expect(css).toContain("--pooka-base-size: 0.75rem;");
    expect(css).toContain("--text-body: var(--pooka-base-size);");
    expect(css).toContain("--text-meta: max(0.6875rem, calc(var(--pooka-base-size) - 0.0625rem));");
    expect(css).toContain("--text-heading: calc(var(--pooka-base-size) + 0.125rem);");
    expect(css).toContain("--text-title: calc(var(--pooka-base-size) + 0.25rem);");
    expect(css).toContain("--text-body--line-height: max(");
    expect(css).not.toContain("[data-text-area");
  });

  it("sets text-body on the app frame and portal roots, and semantic headings on card/alert titles", () => {
    for (const rel of [
      "src/components/layout/dashboard-frame.tsx",
      "src/components/layout/sidebar.tsx",
      "src/components/ui/popover.tsx",
      "src/components/ui/dialog.tsx",
      "src/components/ui/alert-dialog.tsx",
      "src/components/ui/dropdown-menu.tsx",
      "src/components/ui/select.tsx",
    ]) {
      const source = readFileSync(path.join(rootDir, rel), "utf8");
      expect(source, rel).toContain("text-body");
    }
    for (const rel of ["src/components/ui/card.tsx", "src/components/ui/alert.tsx"]) {
      const source = readFileSync(path.join(rootDir, rel), "utf8");
      expect(source, rel).toContain("text-heading");
    }
    const alertSource = readFileSync(path.join(rootDir, "src/components/ui/alert.tsx"), "utf8");
    expect(alertSource).not.toContain("font-display");
  });

  it("uses semantic type roles rather than raw text sizes across app surfaces", () => {
    const appTargets = [
      "src/components/ui",
      "src/components/chat",
      "src/components/workbench",
      "src/components/settings",
      "src/components/schedule",
      "src/components/states",
      "src/components/a2ui",
      "src/components/dashboard",
      "src/components/admin",
      "src/components/auth",
      "src/components/onboarding",
      "src/components/eval-console",
      "src/components/kibo-ui/status",
      "src/components/marketing/cookie-banner.tsx",
      "src/components/design-gallery/workspace-story.tsx",
      "src/app/[locale]/(dashboard)",
      "src/app/[locale]/(auth)",
      "src/app/[locale]/auth",
      "src/app/[locale]/shared",
      "src/app/[locale]/error.tsx",
      "src/app/not-found.tsx",
    ];
    const rawSize = /\btext-(?:xs|sm|base|lg|xl|[2-9]xl)\b|text-\[\d+(?:\.\d+)?(?:px|rem|em)\]/;
    const offenders: string[] = [];

    for (const relTarget of appTargets) {
      for (const file of walkTsx(path.join(rootDir, relTarget))) {
        const source = readFileSync(file, "utf8");
        if (rawSize.test(source)) offenders.push(path.relative(rootDir, file));
      }
    }

    expect(offenders).toEqual([]);
  });
});
