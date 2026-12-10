"use client";

import { create } from "zustand";
import { DEFAULT_SETTINGS_SECTION, type SettingsSection } from "@/lib/settings-sections";

interface SettingsViewState {
  /** The section shown over the app, or null when settings are closed. */
  section: SettingsSection | null;
  /** The control that opened settings; focus returns to it on close. */
  invoker: HTMLElement | null;
  open: (section?: SettingsSection, invoker?: HTMLElement | null) => void;
  select: (section: SettingsSection) => void;
  close: () => HTMLElement | null;
}

/** Full-window settings over the dashboard. The screen underneath stays mounted. */
export const useSettingsViewStore = create<SettingsViewState>((set, get) => ({
  section: null,
  invoker: null,
  open: (section = DEFAULT_SETTINGS_SECTION, invoker) =>
    set((state) => ({
      section,
      invoker: state.section ? state.invoker : invoker === undefined ? (document.activeElement as HTMLElement | null) : invoker,
    })),
  select: (section) => set({ section }),
  close: () => {
    const invoker = get().invoker;
    set({ section: null, invoker: null });
    return invoker;
  },
}));
