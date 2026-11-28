import { afterEach, describe, expect, it } from "vitest";
import { applyWorkspaceColors, darkThemes, type DarkThemeId } from "./dark-themes";

function channels(hex: string) {
  return [1, 3, 5].map((start) => Number.parseInt(hex.slice(start, start + 2), 16));
}

function luminance(rgb: number[]) {
  const [red, green, blue] = rgb.map((value) => {
    const channel = value / 255;
    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * red! + 0.7152 * green! + 0.0722 * blue!;
}

function contrast(foreground: string, background: string, tint = 0) {
  const fg = channels(foreground);
  const bg = channels(background).map((channel, i) => channel * (1 - tint) + fg[i]! * tint);
  const [low, high] = [luminance(fg), luminance(bg)].sort((a, b) => a - b);
  return (high! + 0.05) / (low! + 0.05);
}

describe("dark theme accessibility", () => {
  afterEach(() => document.documentElement.removeAttribute("style"));

  it.each(Object.entries(darkThemes))(
    "%s has usable text, focus, input and status colors",
    (id, { colors }) => {
      for (const surface of [
        colors.background,
        colors.surface,
        colors.popover,
        colors.muted,
        colors.selection,
      ]) {
        for (const text of [colors.foreground, colors.mutedForeground, colors.link])
          expect(contrast(text, surface)).toBeGreaterThanOrEqual(4.5);
        for (const control of [colors.input, colors.focus, colors.accent])
          expect(contrast(control, surface)).toBeGreaterThanOrEqual(3);
      }
      for (const status of [colors.warning, colors.danger, colors.success])
        expect(contrast(status, colors.muted, 0.1)).toBeGreaterThanOrEqual(4.5);
      for (const token of [colors.keyword, colors.string, colors.number, colors.function])
        expect(contrast(token, colors.muted)).toBeGreaterThanOrEqual(4.5);

      const style = document.documentElement.style;
      applyWorkspaceColors(style, id as DarkThemeId, "default");
      const property = (name: string) => style.getPropertyValue("--color-" + name);
      for (const button of ["primary", "destructive"])
        expect(contrast(property(button + "-foreground"), property(button))).toBeGreaterThanOrEqual(
          4.5,
        );
    },
  );

  it("keeps custom button accents separate from text colors and preserves hover contrast", () => {
    const style = document.documentElement.style;
    applyWorkspaceColors(style, "nord", "#767676");
    expect(style.getPropertyValue("--pooka-action")).toBe("#767676");
    expect(style.getPropertyValue("--pooka-action-hover")).toBe(
      "color-mix(in srgb, #767676 88%, #ffffff)",
    );
    expect(style.getPropertyValue("--pooka-action-border")).toBe("var(--color-input)");
    expect(style.getPropertyValue("--color-primary")).toBe(darkThemes.nord.colors.link);
    expect(
      contrast(style.getPropertyValue("--pooka-action-foreground"), "#767676"),
    ).toBeGreaterThanOrEqual(4.5);
    expect(style.getPropertyValue("--color-ring")).toBe(darkThemes.nord.colors.focus);
    expect(style.getPropertyValue("--pooka-syntax-keyword")).toBe(darkThemes.nord.colors.keyword);
    applyWorkspaceColors(style, "default", "#174a63");
    expect(style.getPropertyValue("--pooka-action")).toBe("#174a63");
    expect(style.getPropertyValue("--color-primary")).toBe("");
    expect(style.getPropertyValue("--color-ring")).toBe("");
    expect(style.getPropertyValue("--pooka-syntax-keyword")).toBe("");
    applyWorkspaceColors(style, "default", "default");
    expect(style.getPropertyValue("--pooka-action")).toBe("");
  });
});
