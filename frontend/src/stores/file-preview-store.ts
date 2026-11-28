"use client";

import { create } from "zustand";
import type { ChatMessageFile } from "@/types";

interface FilePreviewState {
  /** Currently-opened file metadata. null = panel closed. */
  file: ChatMessageFile | null;
  invoker: HTMLElement | null;
  open: (file: ChatMessageFile, invoker: HTMLElement) => void;
  close: () => void;
}

export const useFilePreviewStore = create<FilePreviewState>((set) => ({
  file: null,
  invoker: null,
  open: (file, invoker) => set({ file, invoker }),
  close: () => set({ file: null, invoker: null }),
}));
