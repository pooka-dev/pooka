"use client";

import { create } from "zustand";
import { DEFAULT_SETTINGS_SECTION, type SettingsSection } from "@/lib/settings-sections";

interface SettingsViewState {
  /** The section shown over the app, or null when settings are closed. */
  section: SettingsSection | null;
  /** The control that opened settings; focus returns to it on close. */
  invoker: HTMLElement | null;
  /** The last screen outside `/settings/*`, where the settings routes return on close. */
  returnTo: string | null;
  /** A part of the section to bring into view once it renders, e.g. `discovered`. */
  focusTarget: string | null;
  open: (section?: SettingsSection, invoker?: HTMLElement | null, focusTarget?: string) => void;
  takeFocusTarget: () => string | null;
  select: (section: SettingsSection) => void;
  close: () => HTMLElement | null;
}

/** Full-window settings over the dashboard. The screen underneath stays mounted. */
export const useSettingsViewStore = create<SettingsViewState>((set, get) => ({
  section: null,
  invoker: null,
  returnTo: null,
  focusTarget: null,
  open: (section = DEFAULT_SETTINGS_SECTION, invoker, focusTarget) =>
    set((state) => ({
      section,
      focusTarget: focusTarget ?? null,
      invoker: state.section ? state.invoker : invoker === undefined ? (document.activeElement as HTMLElement | null) : invoker,
    })),
  select: (section) => set({ section, focusTarget: null }),
  takeFocusTarget: () => {
    const target = get().focusTarget;
    if (target) set({ focusTarget: null });
    return target;
  },
  close: () => {
    const invoker = get().invoker;
    set({ section: null, invoker: null, focusTarget: null });
    return invoker;
  },
}));
