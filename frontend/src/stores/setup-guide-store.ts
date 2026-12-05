"use client";

import { create } from "zustand";
import { persist } from "zustand/middleware";

export type SetupGuideStep = "runner" | "browser";

interface SetupGuideState {
  open: boolean;
  /** Opened by the app on a first run rather than by the user, so it leaves focus in the chat. */
  automatic: boolean;
  step: SetupGuideStep;
  invoker: HTMLElement | null;
  /** Users who closed the automatic guide without finishing it. Finishing is recorded on the server. */
  dismissed: string[];
  show: (options?: { invoker?: HTMLElement | null; step?: SetupGuideStep; automatic?: boolean }) => void;
  close: () => void;
  dismiss: (userId: string) => void;
}

export const useSetupGuideStore = create<SetupGuideState>()(
  persist(
    (set) => ({
      open: false,
      automatic: false,
      step: "runner",
      invoker: null,
      dismissed: [],
      show: ({ invoker = null, step = "runner", automatic = false } = {}) =>
        set({ open: true, automatic, step, invoker }),
      close: () => set({ open: false, automatic: false, invoker: null }),
      dismiss: (userId) =>
        set((state) => ({ dismissed: state.dismissed.includes(userId) ? state.dismissed : [...state.dismissed, userId] })),
    }),
    { name: "setup-guide", version: 1, partialize: (state) => ({ dismissed: state.dismissed }) },
  ),
);
