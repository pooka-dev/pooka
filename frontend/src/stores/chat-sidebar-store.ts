"use client";

import { create } from "zustand";

export type ConversationView = "active" | "archived";

interface ChatSidebarState {
  isOpen: boolean;
  view: ConversationView;
  setView: (view: ConversationView) => void;
  scheduleOpen: boolean;
  setScheduleOpen: (open: boolean) => void;
  open: () => void;
  close: () => void;
  toggle: () => void;
}

export const useChatSidebarStore = create<ChatSidebarState>((set) => ({
  isOpen: false,
  view: "active",
  setView: (view) => set({ view }),
  scheduleOpen: false,
  setScheduleOpen: (scheduleOpen) => set({ scheduleOpen }),
  open: () => set({ isOpen: true }),
  close: () => set({ isOpen: false }),
  toggle: () => set((state) => ({ isOpen: !state.isOpen })),
}));
