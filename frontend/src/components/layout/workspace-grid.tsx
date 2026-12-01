"use client";

import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";

import { useWorkspaceViewStore } from "@/stores/workspace-view-store";

export const WorkspaceGridHost = createContext<HTMLElement | null>(null);

/** Minimum widths of the room list (200), chat (440) and a work panel (360) side by side at 100% interface size. */
export const WORKSPACE_SIDE_BY_SIDE_WIDTH = 1000;
/** Below this height at 100% interface size, a chat row and a work row are too short to use together. */
export const WORKSPACE_STACK_MIN_HEIGHT = 480;

export type WorkspaceArrangement = "side" | "stacked" | "focus";
export type WorkspaceFront = "chat" | "work";

interface WorkspaceLayout {
  arrangement: WorkspaceArrangement;
  toolsOpen: boolean;
  front: WorkspaceFront;
  setFront: (front: WorkspaceFront) => void;
  /** A panel the user opened comes to the front; one that opens by itself leaves chat in view. */
  showWork: () => void;
  claimChatSlot: (slot: HTMLElement | null) => void;
}

const WorkspaceLayoutContext = createContext<WorkspaceLayout>({
  arrangement: "side",
  toolsOpen: false,
  front: "chat",
  setFront: () => {},
  showWork: () => {},
  claimChatSlot: () => {},
});
const ChatSlotScope = createContext(true);
/** False while the chat column is hidden, such as on the schedule view, so the work grid stays visible. */
export const WorkspaceChatSlotScope = ChatSlotScope.Provider;

export function useWorkspaceGridHost() {
  return useContext(WorkspaceGridHost);
}

export function useWorkspaceLayout() {
  return useContext(WorkspaceLayoutContext);
}

export function workspaceArrangement(width: number, height: number, scale: number, chatSlot: boolean): WorkspaceArrangement {
  if (width <= 0 || width >= WORKSPACE_SIDE_BY_SIDE_WIDTH * scale) return "side";
  return chatSlot && height < WORKSPACE_STACK_MIN_HEIGHT * scale ? "focus" : "stacked";
}

type MovableElement = HTMLElement & { moveBefore?: (node: Node, child: Node | null) => void };

/** Panels keep their React state in the host; only the host node changes parent. */
function moveHost(host: HTMLElement, destination: MovableElement) {
  if (host.parentElement === destination) return;
  if (destination.moveBefore && destination.isConnected && host.isConnected) {
    destination.moveBefore(host, null);
    return;
  }
  const active = document.activeElement;
  const focused = active instanceof HTMLElement && host.contains(active) ? active : null;
  const offsets = Array.from(host.querySelectorAll("*"))
    .filter((element) => element.scrollLeft || element.scrollTop)
    .map((element) => [element, element.scrollLeft, element.scrollTop] as const);
  destination.appendChild(host);
  for (const [element, left, top] of offsets) {
    element.scrollLeft = left;
    element.scrollTop = top;
  }
  if (focused?.isConnected) focused.focus({ preventScroll: true });
}

function useFrameSize(frame: HTMLElement | null) {
  const [size, setSize] = useState({ width: 0, height: 0 });
  useLayoutEffect(() => {
    if (!frame) return;
    const measure = () => setSize((current) =>
      current.width === frame.clientWidth && current.height === frame.clientHeight
        ? current : { width: frame.clientWidth, height: frame.clientHeight });
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(measure);
    observer.observe(frame);
    return () => observer.disconnect();
  }, [frame]);
  return size;
}

/**
 * Side by side, the work grid sits in the frame's slot. Stacked on the chat page it moves
 * between the messages and the composer, so the composer stays at the bottom of the window.
 */
export function useWorkspaceGrid(frame: HTMLElement | null, frameSlot: HTMLElement | null, toolsClassName: string) {
  const scale = useWorkspaceViewStore((state) => state.uiScale) / 100;
  const { width, height } = useFrameSize(frame);
  const [host, setHost] = useState<HTMLDivElement | null>(null);
  const [chatSlot, setChatSlot] = useState<HTMLElement | null>(null);
  const [tools, setTools] = useState(0);
  const [front, setFront] = useState<WorkspaceFront>("chat");
  const arrangement = workspaceArrangement(width, height, scale, !!chatSlot);
  const latest = useRef({ host, frameSlot });
  useLayoutEffect(() => {
    latest.current = { host, frameSlot };
  });
  // React detaches the ref before it removes the slot, so the grid leaves while still connected.
  const claimChatSlot = useCallback((slot: HTMLElement | null) => {
    const { host: grid, frameSlot: home } = latest.current;
    if (!slot && grid && home && grid.parentElement?.hasAttribute("data-workspace-chat-slot")) moveHost(grid, home);
    setChatSlot(slot);
  }, []);
  const showWork = useCallback(() => setFront("work"), []);

  useLayoutEffect(() => {
    const node = document.createElement("div");
    node.className = toolsClassName;
    node.dataset.workspaceGrid = "";
    setHost(node);
    return () => node.remove();
  }, [toolsClassName]);

  useLayoutEffect(() => {
    const destination = arrangement !== "side" && chatSlot ? chatSlot : frameSlot;
    if (host && destination) moveHost(host, destination);
  }, [host, arrangement, chatSlot, frameSlot]);

  useEffect(() => {
    if (!host || typeof MutationObserver === "undefined") return;
    setTools(host.childElementCount);
    const observer = new MutationObserver(() => {
      setTools(host.childElementCount);
      if (host.childElementCount === 0) setFront("chat");
    });
    observer.observe(host, { childList: true });
    return () => observer.disconnect();
  }, [host]);

  const layout = useMemo<WorkspaceLayout>(() => ({
    arrangement,
    toolsOpen: tools > 0,
    front: tools > 0 ? front : "chat",
    setFront,
    showWork,
    claimChatSlot,
  }), [arrangement, tools, front, showWork, claimChatSlot]);

  return { host, layout };
}

export const WorkspaceLayoutProvider = WorkspaceLayoutContext.Provider;

/** Where the work grid sits on the chat page when it is stacked: after the messages, before the composer. */
export function WorkspaceChatSlot() {
  const { claimChatSlot } = useWorkspaceLayout();
  const enabled = useContext(ChatSlotScope);
  return <div ref={enabled ? claimChatSlot : undefined} data-workspace-chat-slot className="contents" />;
}
