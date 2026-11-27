import workspaceView from "../../../desktop/workspace-view-options.json";

export const locales = ["en", "ko"] as const;
export type Locale = (typeof locales)[number];
const configuredLocale = workspaceView.defaults.locale;
export const defaultLocale: Locale = isLocale(configuredLocale) ? configuredLocale : "en";
export const localeCookie = "pooka_locale";

export function isLocale(value: unknown): value is Locale {
  return value === "en" || value === "ko";
}

export function readLocaleCookie() {
  if (typeof document === "undefined") return undefined;
  const value = document.cookie
    .split("; ")
    .find((part) => part.startsWith(localeCookie + "="))
    ?.slice(localeCookie.length + 1);
  return isLocale(value) ? value : undefined;
}
