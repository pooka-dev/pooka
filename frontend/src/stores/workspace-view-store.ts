"use client";

import { create } from "zustand";

export const workspaceViewOptions = {
  density: ["compact", "standard", "comfortable"],
  roomWidth: ["narrow", "standard", "wide"],
  readingWidth: ["focused", "standard", "full"],
  theme: ["light", "dark", "system"],
  uiScale: ["90", "100", "110", "125", "150"],
  chatFont: ["app", "systemSans", "systemSerif"],
  chatSize: ["12", "14", "16", "18"],
} as const;

type WorkspaceView = {
  [Field in keyof typeof workspaceViewOptions]: (typeof workspaceViewOptions)[Field][number];
};

type WorkspaceViewState = WorkspaceView & {
  ready: boolean;
  error: boolean;
  setView: (change: Partial<WorkspaceView>) => void;
  retrySave: () => void;
};

interface DesktopPreferences {
  getWorkspaceView(): Promise<Partial<WorkspaceView>>;
  setWorkspaceView(view: WorkspaceView): Promise<void>;
}

export const workspaceViewDefaults: WorkspaceView = {
  density: "standard",
  roomWidth: "standard",
  readingWidth: "standard",
  theme: "system",
  uiScale: "100",
  chatFont: "app",
  chatSize: "14",
};
const storagePrefix = "pooka.workspace-view.v1.";
const legacyThemeKey = "theme-storage";
const fields = Object.keys(workspaceViewDefaults) as (keyof WorkspaceView)[];

function desktopPreferences() {
  const bridge = (window as Window & { agentKitDesktop?: Partial<DesktopPreferences> })
    .agentKitDesktop;
  if (
    typeof bridge?.getWorkspaceView === "function" &&
    typeof bridge.setWorkspaceView === "function"
  ) {
    return bridge as DesktopPreferences;
  }
}

function isChoice<Field extends keyof WorkspaceView>(
  field: Field,
  value: unknown,
): value is WorkspaceView[Field] {
  return (workspaceViewOptions[field] as readonly unknown[]).includes(value);
}

function parseView(values: Partial<Record<keyof WorkspaceView, unknown>>): WorkspaceView {
  const view = { ...workspaceViewDefaults };
  function readField<Field extends keyof WorkspaceView>(field: Field) {
    const value = values[field];
    if (isChoice(field, value)) view[field] = value;
  }
  fields.forEach(readField);
  return view;
}

function legacyTheme(): WorkspaceView["theme"] | undefined {
  const stored = localStorage.getItem(legacyThemeKey);
  if (!stored) return;
  try {
    const value: unknown = JSON.parse(stored)?.state?.theme;
    if (isChoice("theme", value)) return value;
  } catch {
    // A damaged legacy theme can use the default.
  }
}

let revision = 0;
let loading = false;

function readBrowserView() {
  const values = Object.fromEntries(
    fields.map((field) => [field, localStorage.getItem(storagePrefix + field)]),
  );
  return parseView({ ...values, theme: values.theme ?? legacyTheme() });
}

function onBrowserStorage(event: StorageEvent) {
  if (event.key !== null && event.key !== legacyThemeKey && !event.key.startsWith(storagePrefix))
    return;
  try {
    useWorkspaceViewStore.setState({ ...readBrowserView(), error: false });
  } catch {
    useWorkspaceViewStore.setState({ error: true });
  }
}

export const useWorkspaceViewStore = create<WorkspaceViewState>((set, get) => ({
  ...workspaceViewDefaults,
  ready: false,
  error: false,
  setView(change) {
    const current = get();
    if (!current.ready) return;
    const view = parseView({ ...current, ...change });
    const lastChange = ++revision;
    set({ ...view, error: false });
    const failed = () => {
      if (lastChange === revision) set({ error: true });
    };

    const desktop = desktopPreferences();
    if (desktop) {
      // The main process commits messages from this renderer in arrival order.
      void desktop.setWorkspaceView(view).catch(failed);
    } else {
      try {
        // Different tabs may change different controls before either sees the storage event.
        for (const field of fields) {
          if (field in change) localStorage.setItem(storagePrefix + field, view[field]);
        }
        set(readBrowserView());
      } catch {
        failed();
      }
    }
  },
  retrySave: () => get().setView(parseView(get())),
}));

export async function initializeWorkspaceView(): Promise<void> {
  if (typeof window === "undefined" || loading || useWorkspaceViewStore.getState().ready) return;
  loading = true;
  try {
    const desktop = desktopPreferences();
    if (!desktop) window.addEventListener("storage", onBrowserStorage);
    if (!desktop) {
      useWorkspaceViewStore.setState({ ...readBrowserView(), ready: true, error: false });
      return;
    }
    const stored = (await desktop.getWorkspaceView()) ?? {};
    let theme = stored.theme;
    if (theme === undefined) {
      try {
        theme = legacyTheme();
      } catch {
        // The desktop profile is available even if legacy browser storage isn't.
      }
    }
    const view = parseView({ ...stored, theme });
    try {
      if (theme !== undefined && stored.theme === undefined) await desktop.setWorkspaceView(view);
      useWorkspaceViewStore.setState({ ...view, ready: true, error: false });
    } catch {
      useWorkspaceViewStore.setState({ ...view, ready: true, error: true });
    }
  } catch {
    useWorkspaceViewStore.setState({ ...workspaceViewDefaults, ready: true, error: true });
  } finally {
    loading = false;
  }
}
