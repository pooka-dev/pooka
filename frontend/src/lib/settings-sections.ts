import { ROUTES } from "./constants";

export const SETTINGS_SECTIONS = [
  "runners",
  "extensions",
  "browser",
  "documents",
  "appearance",
  "app",
  "profile",
  "account",
  "slash-commands",
  "notifications",
  "masking",
] as const;

export type SettingsSection = (typeof SETTINGS_SECTIONS)[number];

/** The search parameter that opens settings over the current screen, e.g. `?settings=runners`. */
export const SETTINGS_PARAM = "settings";
export const DEFAULT_SETTINGS_SECTION: SettingsSection = "runners";

/** Each section also has a page route, kept for links and the command palette. */
export const SETTINGS_ROUTES: Record<SettingsSection, string> = {
  runners: ROUTES.SETTINGS_RUNTIME,
  extensions: ROUTES.SETTINGS_EXTENSIONS,
  browser: ROUTES.SETTINGS_BROWSER,
  documents: ROUTES.SETTINGS_DOCUMENTS,
  masking: ROUTES.SETTINGS_MASKING,
  appearance: ROUTES.SETTINGS_APPEARANCE,
  app: ROUTES.SETTINGS_APP,
  profile: ROUTES.SETTINGS_PROFILE,
  account: ROUTES.SETTINGS_ACCOUNT,
  "slash-commands": ROUTES.SETTINGS_SLASH_COMMANDS,
  notifications: ROUTES.SETTINGS_NOTIFICATIONS,
};

export function isSettingsSection(value: unknown): value is SettingsSection {
  return typeof value === "string" && (SETTINGS_SECTIONS as readonly string[]).includes(value);
}

/** The section a `/settings/...` path (without locale) shows, or null outside settings. */
export function settingsSectionForPath(path: string): SettingsSection | null {
  const match = SETTINGS_SECTIONS.find((id) => path === SETTINGS_ROUTES[id] || path.startsWith(`${SETTINGS_ROUTES[id]}/`));
  if (match) return match;
  return path === ROUTES.SETTINGS ? DEFAULT_SETTINGS_SECTION : null;
}
