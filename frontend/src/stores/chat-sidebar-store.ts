"use client";

import { create } from "zustand";

interface ChatSidebarState {
  isOpen: boolean;
  scheduleOpen: boolean;
  setScheduleOpen: (open: boolean) => void;
  open: () => void;
  close: () => void;
  toggle: () => void;
}

export const useChatSidebarStore = create<ChatSidebarState>((set) => ({
  isOpen: false,
  scheduleOpen: false,
  setScheduleOpen: (scheduleOpen) => set({ scheduleOpen }),
  open: () => set({ isOpen: true }),
  close: () => set({ isOpen: false }),
  toggle: () => set((state) => ({ isOpen: !state.isOpen })),
}));
