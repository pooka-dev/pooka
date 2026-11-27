"use client";

import { create } from "zustand";

/**
 * Leaving a room unmounts its chat thread, which stops a running CLI attempt. While a run is
 * active, room changes wait here until the user chooses to stay or to stop and leave.
 */
interface CliRunGuardState {
  busy: boolean;
  pending: (() => void) | null;
  setBusy: (busy: boolean) => void;
  guard: (action: () => void) => void;
  stay: () => void;
  take: () => (() => void) | null;
}

export const useCliRunGuardStore = create<CliRunGuardState>((set, get) => ({
  busy: false,
  pending: null,
  setBusy: (busy) => set(busy ? { busy } : { busy, pending: null }),
  guard: (action) => {
    if (get().busy) set({ pending: action });
    else action();
  },
  stay: () => set({ pending: null }),
  take: () => {
    const action = get().pending;
    set({ pending: null });
    return action;
  },
}));
