"use client";

import { create } from "zustand";
import type { ChatMessageFile } from "@/types";

export type WorkspacePreview = {
  roomId: string;
  filename: string;
  section?: "files" | "downloads";
  /** Sub-folder under the section, e.g. `artifacts/<id>`. */
  dir?: string;
  title?: string;
};
type EditorScope = "preview" | "workbench";

interface FilePreviewState {
  file: ChatMessageFile | null;
  workspace: WorkspacePreview | null;
  invoker: HTMLElement | null;
  dirty: boolean;
  previewDirty: boolean;
  workbenchDirty: boolean;
  pending: (() => void) | null;
  onStay: (() => void) | null;
  pendingFocus: HTMLElement | null;
  pendingScope?: EditorScope;
  previewGeneration: number;
  workbenchGeneration: number;
  setDirty: (dirty: boolean) => void;
  setWorkbenchDirty: (dirty: boolean) => void;
  guard: (action: () => void, onStay?: () => void, scope?: EditorScope) => void;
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
  previewDirty: false,
  workbenchDirty: false,
  pending: null,
  onStay: null,
  pendingFocus: null,
  previewGeneration: 0,
  workbenchGeneration: 0,
  setDirty: (previewDirty) => set(({ workbenchDirty }) => ({ previewDirty, dirty: previewDirty || workbenchDirty })),
  setWorkbenchDirty: (workbenchDirty) => set(({ previewDirty }) => ({ workbenchDirty, dirty: previewDirty || workbenchDirty })),
  guard: (action, onStay, scope) => {
    const state = get();
    const blocked = scope === "preview" ? state.previewDirty :
      scope === "workbench" ? state.workbenchDirty : state.dirty;
    if (blocked) set({
      pending: action,
      pendingScope: scope,
      onStay: onStay ?? null,
      pendingFocus: document.activeElement instanceof HTMLElement ? document.activeElement : null,
    });
    else action();
  },
  stay: () => {
    const { onStay } = get();
    set({ pending: null, pendingScope: undefined, onStay: null });
    onStay?.();
  },
  discard: () => {
    const { pending, pendingScope, ...state } = get();
    const discardPreview = pendingScope !== "workbench" && state.previewDirty;
    const discardWorkbench = pendingScope !== "preview" && state.workbenchDirty;
    const previewDirty = state.previewDirty && !discardPreview;
    const workbenchDirty = state.workbenchDirty && !discardWorkbench;
    set({
      dirty: previewDirty || workbenchDirty, previewDirty, workbenchDirty,
      pending: null, pendingScope: undefined, onStay: null, pendingFocus: null,
      previewGeneration: state.previewGeneration + Number(discardPreview),
      workbenchGeneration: state.workbenchGeneration + Number(discardWorkbench),
    });
    pending?.();
  },
  open: (file, invoker) => get().guard(() => set({ file, workspace: null, invoker }), undefined, "preview"),
  openWorkspace: (workspace, invoker) => get().guard(() => set({ file: null, workspace, invoker }), undefined, "preview"),
  reset: () => set(({ workbenchDirty }) => ({
    file: null, workspace: null, invoker: null, dirty: workbenchDirty, previewDirty: false,
    pending: null, pendingScope: undefined, onStay: null, pendingFocus: null,
  })),
}));
