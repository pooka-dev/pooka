"use client";

import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useShallow } from "zustand/react/shallow";

import { useWorkspaceViewStore } from "@/stores/workspace-view-store";
import {
  arrangePaneNodes,
  fitGridPanes,
  paneKindOf,
  paneRange,
  paneWidthChange,
  reorderPanes,
  WORKSPACE_MAIN_MIN,
  type WorkspacePaneKind,
} from "./workspace-panes";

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

export interface PaneDividerProps {
  geometry: string;
  value: number;
  min: number;
  max: number;
  scale: number;
  defaultWidth: number;
  growsRight: boolean;
  disabled: boolean;
  resize: (value: number, commit: boolean) => void;
}

interface WorkspacePanes {
  /** Width of a side-by-side grid pane; undefined when the grid is stacked and panes take the full row. */
  width: (kind: WorkspacePaneKind) => number | undefined;
  divider: (kind: WorkspacePaneKind) => PaneDividerProps | null;
  /** Puts newly opened grid panes in the saved order. */
  arrange: () => void;
  /** Saves a pane's new position among `visible` and announces it. */
  move: (kind: WorkspacePaneKind, visible: WorkspacePaneKind[], target: number, title: string) => void;
  canMove: boolean;
  /** The last keyboard or pointer move, for the frame's live region. */
  announcement: PaneMove | null;
}

export interface PaneMove {
  title: string;
  position: number;
  total: number;
  key: number;
}

const WorkspacePanesContext = createContext<WorkspacePanes>({
  width: () => undefined,
  divider: () => null,
  arrange: () => {},
  move: () => {},
  canMove: false,
  announcement: null,
});
export const WorkspacePanesProvider = WorkspacePanesContext.Provider;

export function useWorkspacePanes() {
  return useContext(WorkspacePanesContext);
}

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

/**
 * Panels keep their React state in the host; only the host node changes parent.
 * Not `moveBefore`: moving a host that holds a preview iframe or a focused control with it
 * crashed the Electron 45 renderer. A plain move reloads iframes and restores scroll and focus.
 */
function moveHost(host: HTMLElement, destination: HTMLElement) {
  if (host.parentElement === destination) return;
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
export function useWorkspaceGrid(
  frame: HTMLElement | null,
  frameSlot: HTMLElement | null,
  toolsClassName: string,
  mainMin = WORKSPACE_MAIN_MIN,
) {
  const scale = useWorkspaceViewStore((state) => state.uiScale) / 100;
  const view = useWorkspaceViewStore(useShallow((state) => ({
    paneOrder: state.paneOrder,
    paneWidths: state.paneWidths,
    previewWidth: state.previewWidth,
    filesWidth: state.filesWidth,
    ready: state.ready,
    save: state.setView,
  })));
  const { width, height } = useFrameSize(frame);
  const [host, setHost] = useState<HTMLDivElement | null>(null);
  const [chatSlot, setChatSlot] = useState<HTMLElement | null>(null);
  const [kinds, setKinds] = useState<WorkspacePaneKind[]>([]);
  const [override, setOverride] = useState<{ kind: WorkspacePaneKind; width: number } | null>(null);
  const [announcement, setAnnouncement] = useState<PaneMove | null>(null);
  const tools = kinds.length;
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

  useLayoutEffect(() => {
    if (host) host.dataset.arrangement = arrangement;
  }, [host, arrangement]);

  useEffect(() => {
    if (!host || typeof MutationObserver === "undefined") return;
    const read = () => setKinds((current) => {
      const next = Array.from(host.children).map((child, index) => paneKindOf(child) ?? (`pane-${index}` as WorkspacePaneKind));
      return next.length === current.length && next.every((kind, index) => kind === current[index]) ? current : next;
    });
    read();
    const observer = new MutationObserver(() => {
      read();
      if (host.childElementCount === 0) setFront("chat");
    });
    observer.observe(host, { childList: true });
    return () => observer.disconnect();
  }, [host]);

  const arrange = useCallback(() => {
    if (host) arrangePaneNodes(host, useWorkspaceViewStore.getState().paneOrder);
  }, [host]);
  useLayoutEffect(() => arrange(), [arrange, view.paneOrder, kinds]);

  const side = arrangement === "side";
  const available = Math.max(0, width - mainMin * scale);
  // A drag in progress fits like a saved width, so later panes give way as the pane grows.
  const preferences = useMemo(() => override
    ? { ...view, ...paneWidthChange(view, override.kind, override.width / scale) }
    : view, [view, override, scale]);
  const fit = useMemo(() => fitGridPanes(available, scale, kinds, preferences), [available, scale, kinds, preferences]);
  const toolsWidth = Math.min(fit.total, available);
  useLayoutEffect(() => {
    if (!frame) return;
    if (side && tools > 0) frame.style.setProperty("--workspace-tools-width", toolsWidth + "px");
    else frame.style.removeProperty("--workspace-tools-width");
  }, [frame, side, tools, toolsWidth]);

  const panes = useMemo<WorkspacePanes>(() => {
    const geometry = [available, scale, side, ...kinds].join(":");
    const paneWidth = (kind: WorkspacePaneKind) => {
      if (!side || !fit.widths.has(kind)) return undefined;
      return fit.widths.get(kind);
    };
    return {
      width: paneWidth,
      divider(kind) {
        const value = paneWidth(kind);
        if (value === undefined) return null;
        const range = paneRange(kind);
        const min = range.min * scale;
        // Growing takes free space first, then later panes down to their minimum.
        const later = kinds.slice(kinds.indexOf(kind) + 1)
          .reduce((sum, other) => sum + fit.widths.get(other)! - fit.minimum.get(other)!, 0);
        const max = Math.max(min, Math.min(range.max * scale, value + fit.slack + later));
        return {
          geometry,
          value, min, max, scale,
          defaultWidth: range.default * scale,
          growsRight: false,
          disabled: !view.ready || max <= min,
          resize(next, commit) {
            if (!commit) {
              setOverride({ kind, width: next });
              return;
            }
            setOverride(null);
            view.save(paneWidthChange(view, kind, next / scale));
          },
        };
      },
      arrange,
      move(kind, visible, target, title) {
        const from = visible.indexOf(kind);
        const position = Math.max(0, Math.min(visible.length - 1, target));
        if (!view.ready || from < 0 || from === position) return;
        view.save({ paneOrder: reorderPanes(view.paneOrder, visible, kind, position) });
        setAnnouncement((current) => ({ title, position: position + 1, total: visible.length, key: (current?.key ?? 0) + 1 }));
      },
      canMove: view.ready,
      announcement,
    };
  }, [available, scale, side, kinds, fit, view, arrange, announcement]);

  const layout = useMemo<WorkspaceLayout>(() => ({
    arrangement,
    toolsOpen: tools > 0,
    front: tools > 0 ? front : "chat",
    setFront,
    showWork,
    claimChatSlot,
  }), [arrangement, tools, front, showWork, claimChatSlot]);

  return { host, layout, panes };
}

export const WorkspaceLayoutProvider = WorkspaceLayoutContext.Provider;

/** Where the work grid sits on the chat page when it is stacked: after the messages, before the composer. */
export function WorkspaceChatSlot() {
  const { claimChatSlot } = useWorkspaceLayout();
  const enabled = useContext(ChatSlotScope);
  return <div ref={enabled ? claimChatSlot : undefined} data-workspace-chat-slot className="contents" />;
}
