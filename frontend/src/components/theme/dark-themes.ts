import catalog from "../../../../desktop/workspace-dark-themes.json";

export const darkThemes = catalog;
export type DarkThemeId = "default" | keyof typeof catalog;

export function darkThemeColors(id: DarkThemeId) {
  return id === "default" ? undefined : darkThemes[id].colors;
}

const colorTokens = {
  "--color-background": "background",
  "--color-foreground": "foreground",
  "--color-card": "surface",
  "--color-card-foreground": "foreground",
  "--color-popover": "popover",
  "--color-popover-foreground": "foreground",
  "--color-secondary": "muted",
  "--color-secondary-foreground": "foreground",
  "--color-muted": "muted",
  "--color-muted-foreground": "mutedForeground",
  "--color-accent": "selection",
  "--color-accent-foreground": "foreground",
  "--color-border": "border",
  "--color-input": "input",
  "--color-ring": "focus",
  "--color-link": "link",
  "--color-status-warning": "warning",
  "--color-status-danger": "danger",
  "--color-status-success": "success",
  "--color-destructive": "danger",
  "--color-chart": "accent",
  "--pooka-syntax-text": "foreground",
  "--pooka-syntax-comment": "mutedForeground",
  "--pooka-syntax-keyword": "keyword",
  "--pooka-syntax-string": "string",
  "--pooka-syntax-number": "number",
  "--pooka-syntax-function": "function",
  "--pooka-syntax-added": "success",
  "--pooka-syntax-removed": "danger",
} as const;

function setColor(style: CSSStyleDeclaration, property: string, value?: string) {
  if (value) style.setProperty(property, value);
  else style.removeProperty(property);
}

function buttonForeground(hex: string) {
  const linear = [1, 3, 5].map((start) => {
    const channel = Number.parseInt(hex.slice(start, start + 2), 16) / 255;
    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  });
  const luminance = linear[0]! * 0.2126 + linear[1]! * 0.7152 + linear[2]! * 0.0722;
  return luminance > 0.179 ? "#000000" : "#ffffff";
}

export function applyWorkspaceColors(style: CSSStyleDeclaration, id: DarkThemeId, accent: string) {
  const colors = darkThemeColors(id);
  for (const [property, role] of Object.entries(colorTokens)) {
    setColor(style, property, colors?.[role]);
  }
  setColor(style, "--color-primary", colors?.link);
  setColor(style, "--color-primary-foreground", colors && buttonForeground(colors.link));
  setColor(style, "--color-destructive-foreground", colors && buttonForeground(colors.danger));
  setColor(style, "--pooka-syntax-added-bg", colors && statusTint(colors.success, colors.muted));
  setColor(style, "--pooka-syntax-removed-bg", colors && statusTint(colors.danger, colors.muted));

  const button = accent === "default" ? colors?.accent : accent;
  const foreground = button && buttonForeground(button);
  const contrastEnd = foreground === "#ffffff" ? "#000000" : "#ffffff";
  setColor(style, "--pooka-action", button);
  setColor(style, "--pooka-action-foreground", foreground);
  setColor(
    style,
    "--pooka-action-hover",
    button && `color-mix(in srgb, ${button} 88%, ${contrastEnd})`,
  );
  setColor(style, "--pooka-action-border", accent !== "default" ? "var(--color-input)" : undefined);
}

function statusTint(status: string, surface: string) {
  return `color-mix(in srgb, ${status} 10%, ${surface})`;
}
