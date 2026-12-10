"use client";

import { create } from "zustand";
import schema from "../../../desktop/workspace-view-options.json";
import { fields, isValue, readValues } from "../../../desktop/workspace-view-values.cjs";
import type { DarkThemeId } from "@/components/theme/dark-themes";
import { readLocaleCookie, type Locale } from "@/lib/workspace-locale";

export type WorkspaceView = {
  locale: Locale;
  density: number;
  roomWidth: number;
  previewWidth: number;
  filesWidth: number;
  sidebarCollapsed: boolean;
  readingWidth: number;
  readingFullWidth: boolean;
  theme: "light" | "dark" | "system";
  darkTheme: DarkThemeId;
  accent: string;
  uiScale: number;
  uiFont: string;
  baseSize: number;
  chatLineHeight: number;
  /** Work grid and dock pane kinds in the user's order; panes not listed follow in opening order. */
  paneOrder: WorkspacePaneKind[];
  /** Saved widths of work grid panes at 100% interface size; preview and files use their dock widths. */
  paneWidths: Partial<Record<WorkspaceGridPaneKind, number>>;
};

export type WorkspaceGridPaneKind = keyof typeof schema.panes;
export type WorkspacePaneKind = WorkspaceGridPaneKind | keyof typeof schema.dockPanes;

type WorkspaceViewState = WorkspaceView & {
  ready: boolean;
  loadError: boolean;
  error: boolean;
  setView: (change: Partial<WorkspaceView>) => void;
  retrySave: () => void;
};

interface DesktopPreferences {
  getWorkspaceView(): Promise<Partial<WorkspaceView>>;
  setWorkspaceView(view: WorkspaceView): Promise<void>;
}

export const workspaceViewDefaults = schema.defaults as WorkspaceView;
export const workspaceViewRanges = schema.ranges;
export const workspacePaneRanges = schema.panes;
export const workspaceDockPanes = schema.dockPanes;
export const isWorkspaceFont = (value: string) => isValue("uiFont", value);
// v3 adds pane order and widths; an older build that saves v2 cannot drop them.
const key = "pooka.workspace-view.v3";
const previousKey = "pooka.workspace-view.v2";
const legacyPrefix = "pooka.workspace-view.v1.";
const legacyThemeKey = "theme-storage";

function desktopPreferences() {
  const bridge = (window as Window & { agentKitDesktop?: Partial<DesktopPreferences> })
    .agentKitDesktop;
  if (
    typeof bridge?.getWorkspaceView === "function" &&
    typeof bridge.setWorkspaceView === "function"
  ) return bridge as DesktopPreferences;
}

function parseView(values: unknown, existing?: boolean): WorkspaceView {
  return readValues(values, existing) as WorkspaceView;
}

function legacyTheme(): WorkspaceView["theme"] | undefined {
  const stored = localStorage.getItem(legacyThemeKey);
  if (!stored) return;
  try {
    const value = JSON.parse(stored)?.state?.theme;
    if (isValue("theme", value)) return value;
  } catch {
    // A damaged legacy theme has no readable preference.
  }
}

let revision = 0;
let loading = false;

function readBrowserView(initialLocale?: Locale) {
  const locale = readLocaleCookie() ?? initialLocale;
  const current = localStorage.getItem(key) ?? localStorage.getItem(previousKey);
  if (current !== null) {
    const stored = JSON.parse(current);
    if (!stored || typeof stored !== "object" || Array.isArray(stored)) {
      throw new TypeError("Invalid workspace view settings");
    }
    return parseView({ ...stored, locale: stored.locale ?? locale }, Object.keys(stored).length > 0);
  }
  const legacyFields = [...fields, "chatSize", "chatFont", "composerFont"];
  const values = Object.fromEntries(legacyFields.map((field) => [
    field, localStorage.getItem(legacyPrefix + field),
  ]));
  const theme = values.theme ?? legacyTheme();
  const existing = theme != null || Object.values(values).some((value) => value !== null);
  return parseView({ ...values, locale, theme }, existing);
}

function onBrowserStorage(event: StorageEvent) {
  if (event.key !== null && event.key !== key && event.key !== previousKey && event.key !== legacyThemeKey &&
      !event.key.startsWith(legacyPrefix)) return;
  try {
    useWorkspaceViewStore.setState({ ...readBrowserView(), ready: true, error: false, loadError: false });
  } catch {
    useWorkspaceViewStore.setState({ ready: false, loadError: true });
  }
}

export const useWorkspaceViewStore = create<WorkspaceViewState>((set, get) => ({
  ...workspaceViewDefaults,
  ready: false,
  loadError: false,
  error: false,
  setView(change) {
    const current = get();
    if (!current.ready) return;
    const view = parseView({ ...current, ...change }, false);
    const lastChange = ++revision;
    set({ ...view, error: false });
    const failed = () => {
      if (lastChange === revision) set({ error: true });
    };

    const desktop = desktopPreferences();
    if (desktop) {
      void desktop.setWorkspaceView(view).catch(failed);
    } else {
      try {
        const shared = parseView({ ...readBrowserView(), ...change }, false);
        localStorage.setItem(key, JSON.stringify(shared));
        set(shared);
      } catch {
        failed();
      }
    }
  },
  retrySave: () => get().setView(parseView(get())),
}));

export async function initializeWorkspaceView(initialLocale?: Locale): Promise<void> {
  if (typeof window === "undefined" || loading || useWorkspaceViewStore.getState().ready) return;
  loading = true;
  useWorkspaceViewStore.setState({ loadError: false });
  try {
    const desktop = desktopPreferences();
    if (!desktop) {
      window.addEventListener("storage", onBrowserStorage);
      useWorkspaceViewStore.setState({ ...readBrowserView(initialLocale), ready: true, error: false });
      return;
    }
    const stored = (await desktop.getWorkspaceView()) ?? {};
    let theme = stored.theme;
    if (theme === undefined) {
      try {
        theme = legacyTheme();
      } catch {
        // Legacy web storage is optional in a desktop profile.
      }
    }
    const existing = Object.keys(stored).length > 0 || theme !== undefined;
    const view = parseView({ ...stored, theme }, existing);
    try {
      if (theme !== undefined && stored.theme === undefined) await desktop.setWorkspaceView(view);
      useWorkspaceViewStore.setState({ ...view, ready: true, error: false });
    } catch {
      useWorkspaceViewStore.setState({ ...view, ready: true, error: true });
    }
  } catch {
    useWorkspaceViewStore.setState({ ready: false, loadError: true });
  } finally {
    loading = false;
  }
}
