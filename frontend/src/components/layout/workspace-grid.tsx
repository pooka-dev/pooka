"use client";

import { createContext, useContext, useLayoutEffect, useState } from "react";

import { useWorkspaceViewStore } from "@/stores/workspace-view-store";

export const WorkspaceGridHost = createContext<HTMLElement | null>(null);

/** Minimum widths of the room list (200), chat (440) and a work panel (360) side by side at 100% interface size. */
export const WORKSPACE_SIDE_BY_SIDE_WIDTH = 1000;

export function useWorkspaceGridHost() {
  return useContext(WorkspaceGridHost);
}

export function useStackedWorkspaceTools(frame: HTMLElement | null) {
  const scale = useWorkspaceViewStore((state) => state.uiScale) / 100;
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    if (!frame) return;
    setWidth(frame.clientWidth);
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => setWidth(frame.clientWidth));
    observer.observe(frame);
    return () => observer.disconnect();
  }, [frame]);
  return width > 0 && width < WORKSPACE_SIDE_BY_SIDE_WIDTH * scale;
}
