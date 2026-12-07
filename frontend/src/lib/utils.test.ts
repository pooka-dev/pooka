import { describe, it, expect } from "vitest";
import { cn, displayHostname } from "./utils";

it("formats a web source hostname and passes through unreadable addresses", () => {
  expect(displayHostname("https://www.example.com:8443/archive")).toBe("example.com");
  expect(displayHostname("source from an older run")).toBe("source from an older run");
});

describe("cn utility function", () => {
  it("should merge class names", () => {
    const result = cn("class1", "class2");
    expect(result).toBe("class1 class2");
  });

  it("should handle conditional classes", () => {
    const result = cn("base", { active: true, disabled: false });
    expect(result).toContain("base");
    expect(result).toContain("active");
    expect(result).not.toContain("disabled");
  });

  it("should handle undefined and null values", () => {
    const result = cn("base", undefined, null, "extra");
    expect(result).toBe("base extra");
  });

  it("should merge tailwind classes correctly", () => {
    // tailwind-merge should handle conflicting utilities
    const result = cn("px-2 py-1", "px-4");
    expect(result).toContain("px-4");
    expect(result).toContain("py-1");
  });

  it("keeps POOKA typography and color as separate utilities", () => {
    expect(cn("text-xs text-background", "text-meta")).toBe("text-background text-meta");
    expect(cn("text-title text-muted-foreground", "text-heading text-foreground")).toBe(
      "text-heading text-foreground",
    );
  });

  it("resolves custom POOKA control spacing tokens against standard min-h and size utilities", () => {
    expect(cn("min-h-control px-3", "min-h-12")).toBe("px-3 min-h-12");
    expect(cn("size-control-compact", "size-auto min-h-control-compact")).toBe(
      "size-auto min-h-control-compact",
    );
  });

  it("should handle empty input", () => {
    const result = cn();
    expect(result).toBe("");
  });

  it("should handle array of classes", () => {
    const result = cn(["class1", "class2"]);
    expect(result).toContain("class1");
    expect(result).toContain("class2");
  });
});
