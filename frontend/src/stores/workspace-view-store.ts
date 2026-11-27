"use client";

import { create } from "zustand";

export type WorkspaceView = {
  density: "compact" | "standard" | "comfortable";
  roomWidth: "narrow" | "standard" | "wide";
  readingWidth: "focused" | "standard" | "full";
};

type WorkspaceViewState = WorkspaceView & {
  ready: boolean;
  error: boolean;
  setView: (change: Partial<WorkspaceView>) => void;
  resetView: () => void;
};

interface DesktopPreferences {
  getWorkspaceView(): Promise<WorkspaceView>;
  setWorkspaceView(view: WorkspaceView): Promise<void>;
}

const defaults: WorkspaceView = {
  density: "standard",
  roomWidth: "standard",
  readingWidth: "standard",
};
const storagePrefix = "pooka.workspace-view.v1.";
const fields = ["density", "roomWidth", "readingWidth"] as const;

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

function parseView(value: unknown): WorkspaceView {
  if (!value || typeof value !== "object") return defaults;
  const density = "density" in value ? value.density : undefined;
  const width = "roomWidth" in value ? value.roomWidth : undefined;
  const reading = "readingWidth" in value ? value.readingWidth : undefined;
  return {
    density: density === "compact" || density === "comfortable" ? density : "standard",
    roomWidth: width === "narrow" || width === "wide" ? width : "standard",
    readingWidth: reading === "focused" || reading === "full" ? reading : "standard",
  };
}

let revision = 0;
let loading = false;

function readBrowserView() {
  return parseView({
    density: localStorage.getItem(storagePrefix + "density"),
    roomWidth: localStorage.getItem(storagePrefix + "roomWidth"),
    readingWidth: localStorage.getItem(storagePrefix + "readingWidth"),
  });
}

function onBrowserStorage(event: StorageEvent) {
  if (event.key !== null && !event.key.startsWith(storagePrefix)) return;
  try {
    useWorkspaceViewStore.setState({ ...readBrowserView(), error: false });
  } catch {
    useWorkspaceViewStore.setState({ error: true });
  }
}

export const useWorkspaceViewStore = create<WorkspaceViewState>((set, get) => ({
  ...defaults,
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
  resetView: () => get().setView(defaults),
}));

export async function initializeWorkspaceView(): Promise<void> {
  if (typeof window === "undefined" || loading || useWorkspaceViewStore.getState().ready) return;
  loading = true;
  try {
    const desktop = desktopPreferences();
    if (!desktop) window.addEventListener("storage", onBrowserStorage);
    const view = desktop ? await desktop.getWorkspaceView() : readBrowserView();
    useWorkspaceViewStore.setState({ ...parseView(view), ready: true, error: false });
  } catch {
    useWorkspaceViewStore.setState({ ...defaults, ready: true, error: true });
  } finally {
    loading = false;
  }
}
