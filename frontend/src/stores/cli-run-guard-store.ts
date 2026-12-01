"use client";

import { create } from "zustand";
import { useFilePreviewStore } from "./file-preview-store";

/**
 * Leaving a room unmounts its chat thread, which stops a running CLI attempt. While a run is
 * active, room changes wait here until the user chooses to stay or to stop and leave.
 */
interface CliRunGuardState {
  busy: boolean;
  runVersion: number;
  pending: (() => void) | null;
  onStay: (() => void) | null;
  setBusy: (busy: boolean) => void;
  guard: (action: () => void, onStay?: () => void) => void;
  stay: () => void;
  take: () => (() => void) | null;
}

export const useCliRunGuardStore = create<CliRunGuardState>((set, get) => ({
  busy: false,
  runVersion: 0,
  pending: null,
  onStay: null,
  setBusy: (busy) => {
    const current = get();
    set(busy
      ? { busy, runVersion: current.runVersion + Number(!current.busy) }
      : { busy, pending: null, onStay: null });
    if (!busy) current.onStay?.();
  },
  guard: (action, onStay) => {
    useFilePreviewStore.getState().guard(() => {
      if (get().busy) set({ pending: action, onStay: onStay ?? null });
      else action();
    }, onStay);
  },
  stay: () => {
    const callback = get().onStay;
    set({ pending: null, onStay: null });
    callback?.();
  },
  take: () => {
    const action = get().pending;
    set({ pending: null, onStay: null });
    return action;
  },
}));
