"use client";

import { create } from "zustand";
import type { ChatMessageFile } from "@/types";

export type WorkspacePreview = { roomId: string; filename: string; title?: string };

interface FilePreviewState {
  file: ChatMessageFile | null;
  workspace: WorkspacePreview | null;
  invoker: HTMLElement | null;
  dirty: boolean;
  pending: (() => void) | null;
  onStay: (() => void) | null;
  pendingFocus: HTMLElement | null;
  editGeneration: number;
  setDirty: (dirty: boolean) => void;
  guard: (action: () => void, onStay?: () => void) => void;
  stay: () => void;
  discard: () => void;
  open: (file: ChatMessageFile, invoker: HTMLElement) => void;
  openWorkspace: (workspace: WorkspacePreview, invoker: HTMLElement) => void;
  reset: () => void;
}

export const useFilePreviewStore = create<FilePreviewState>((set, get) => ({
  file: null,
  workspace: null,
  invoker: null,
  dirty: false,
  pending: null,
  onStay: null,
  pendingFocus: null,
  editGeneration: 0,
  setDirty: (dirty) => set({ dirty }),
  guard: (action, onStay) => {
    if (get().dirty) set({
      pending: action,
      onStay: onStay ?? null,
      pendingFocus: document.activeElement instanceof HTMLElement ? document.activeElement : null,
    });
    else action();
  },
  stay: () => {
    const { onStay } = get();
    set({ pending: null, onStay: null });
    onStay?.();
  },
  discard: () => {
    const { pending } = get();
    set(({ editGeneration }) => ({
      dirty: false, pending: null, onStay: null, pendingFocus: null, editGeneration: editGeneration + 1,
    }));
    pending?.();
  },
  open: (file, invoker) => get().guard(() => set({ file, workspace: null, invoker })),
  openWorkspace: (workspace, invoker) => get().guard(() => set({ file: null, workspace, invoker })),
  reset: () => set({
    file: null, workspace: null, invoker: null, dirty: false, pending: null, onStay: null, pendingFocus: null,
  }),
}));
