"use client";

import { create } from "zustand";
import type { PermissionLevel } from "@/lib/cli-chat-preferences";
import { useFilePreviewStore } from "@/stores/file-preview-store";

interface PendingArtifactSwitch {
  roomId: string;
  artifactId: string;
  invoker: HTMLElement | null;
}

interface ArtifactPanelState {
  roomId: string | null;
  artifactId: string | null;
  autoOpened: boolean;
  invoker: HTMLElement | null;
  dirty: boolean;
  closeRequestedAt: number;
  pendingSwitch: PendingArtifactSwitch | null;
  permissionLevel: PermissionLevel;
  pendingRevertPrompt: string | null;
  /** A fix request for a failing artifact; added after any text already in the composer. */
  pendingFixPrompt: string | null;
  openArtifact: (
    roomId: string,
    artifactId: string,
    options?: { auto?: boolean; invoker?: HTMLElement | null },
  ) => void;
  requestOpen: (
    roomId: string,
    artifactId: string,
    options?: { auto?: boolean; invoker?: HTMLElement | null },
  ) => boolean;
  requestClose: () => boolean;
  completeCloseOrSwitch: () => void;
  cancelPendingCloseOrSwitch: () => void;
  closeArtifact: () => void;
  setDirty: (dirty: boolean) => void;
  setPermissionLevel: (level: PermissionLevel) => void;
  requestRevert: (prompt: string) => void;
  requestFix: (prompt: string) => void;
  consumeFixPrompt: () => string | null;
  consumeRevertPrompt: () => string | null;
}

export const useArtifactPanelStore = create<ArtifactPanelState>((set, get) => ({
  roomId: null,
  artifactId: null,
  autoOpened: false,
  invoker: null,
  dirty: false,
  closeRequestedAt: 0,
  pendingSwitch: null,
  permissionLevel: 3,
  pendingRevertPrompt: null,
  pendingFixPrompt: null,
  openArtifact: (roomId, artifactId, options) => {
    if (options?.auto) {
      // F2: Never auto-steal the right panel while the user has unsaved edits.
      if (useFilePreviewStore.getState().dirty || get().dirty) return;
    }
    // Single right preview pane at a time: clear read-only file preview when opening an artifact.
    if (!useFilePreviewStore.getState().dirty) {
      useFilePreviewStore.getState().reset();
    }
    set({
      roomId,
      artifactId,
      autoOpened: Boolean(options?.auto),
      invoker: options?.invoker ?? null,
      dirty: false,
      pendingSwitch: null,
      closeRequestedAt: 0,
    });
  },
  requestOpen: (roomId, artifactId, options) => {
    if (options?.auto) {
      get().openArtifact(roomId, artifactId, options);
      return true;
    }
    const state = get();
    if (state.dirty && (state.roomId !== roomId || state.artifactId !== artifactId)) {
      set({
        pendingSwitch: { roomId, artifactId, invoker: options?.invoker ?? null },
        closeRequestedAt: Date.now(),
      });
      return false;
    }
    get().openArtifact(roomId, artifactId, options);
    return true;
  },
  requestClose: () => {
    if (get().dirty) {
      set({ pendingSwitch: null, closeRequestedAt: Date.now() });
      return false;
    }
    set({
      roomId: null,
      artifactId: null,
      autoOpened: false,
      invoker: null,
      dirty: false,
      pendingSwitch: null,
      closeRequestedAt: 0,
    });
    return true;
  },
  completeCloseOrSwitch: () => {
    const pending = get().pendingSwitch;
    if (pending) {
      get().openArtifact(pending.roomId, pending.artifactId, { invoker: pending.invoker });
      return;
    }
    get().closeArtifact();
  },
  cancelPendingCloseOrSwitch: () => set({ pendingSwitch: null }),
  closeArtifact: () =>
    set({
      roomId: null,
      artifactId: null,
      autoOpened: false,
      invoker: null,
      dirty: false,
      pendingSwitch: null,
      closeRequestedAt: 0,
    }),
  setDirty: (dirty) => set({ dirty }),
  setPermissionLevel: (permissionLevel) => set({ permissionLevel }),
  requestRevert: (pendingRevertPrompt) => set({ pendingRevertPrompt }),
  requestFix: (pendingFixPrompt) => set({ pendingFixPrompt }),
  consumeFixPrompt: () => {
    const current = get().pendingFixPrompt;
    if (current) set({ pendingFixPrompt: null });
    return current;
  },
  consumeRevertPrompt: () => {
    const current = get().pendingRevertPrompt;
    if (current) set({ pendingRevertPrompt: null });
    return current;
  },
}));
