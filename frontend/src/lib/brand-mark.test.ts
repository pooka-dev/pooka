import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { BRAND_MARK } from "./brand-mark";

describe("BRAND_MARK", () => {
  it("matches the favicon copied from the landing site", () => {
    const icon = readFileSync(path.join(__dirname, "../app/icon.svg"), "utf8");
    expect(icon).toContain(`viewBox="${BRAND_MARK.viewBox}"`);
    expect(icon).toContain(`d="${BRAND_MARK.body}"`);
    expect(icon).toContain(`d="${BRAND_MARK.visor}"`);
    for (const color of [BRAND_MARK.bodyFill, BRAND_MARK.outline, BRAND_MARK.visorLight, BRAND_MARK.visorDark])
      expect(icon).toContain(color);
  });
});
