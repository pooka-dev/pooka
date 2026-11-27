"use client";

import { create } from "zustand";
import type { SourceItem } from "@/lib/chat-sources";

interface SourcesPanelState {
  isOpen: boolean;
  sources: SourceItem[];
  highlightedIndex: number | null;
  invoker: HTMLElement | null;
  open: (sources: SourceItem[], highlightedIndex: number | null, invoker: HTMLElement) => void;
  close: () => void;
}

export const useSourcesPanelStore = create<SourcesPanelState>((set) => ({
  isOpen: false,
  sources: [],
  highlightedIndex: null,
  invoker: null,
  open: (sources, highlightedIndex, invoker) =>
    set({ isOpen: true, sources, highlightedIndex, invoker }),
  close: () => set({ isOpen: false, highlightedIndex: null, invoker: null }),
}));
