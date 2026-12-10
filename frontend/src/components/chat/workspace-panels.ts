"use client";

import { useLayoutEffect, useState, type RefObject } from "react";
import { useShallow } from "zustand/react/shallow";
import { useWorkspaceGridHost } from "@/components/layout/workspace-grid";
import {
  useWorkspaceViewStore,
  workspaceViewDefaults,
  workspaceViewRanges,
  type WorkspacePaneKind,
} from "@/stores/workspace-view-store";

const CHAT_MIN = 480;
const COMPACT_WIDTH = 768;
export type WorkspacePane = "roomWidth" | "previewWidth" | "filesWidth";
type Widths = Record<WorkspacePane, number>;

/** Preview and files dock in the user's saved order; preview comes first by default. */
export function dockPaneOrder(order: readonly WorkspacePaneKind[]): ["previewWidth", "filesWidth"] | ["filesWidth", "previewWidth"] {
  const files = order.indexOf("files");
  const preview = order.indexOf("preview");
  return files >= 0 && (preview < 0 || files < preview) ? ["filesWidth", "previewWidth"] : ["previewWidth", "filesWidth"];
}

export function fitWorkspacePanels(
  available: number,
  scale: number,
  widths: Widths,
  requested: { rooms: boolean; preview: boolean; files: boolean },
  nativeTitlebar = false,
) {
  const compact = available < COMPACT_WIDTH * scale;
  const rooms = requested.rooms && !compact;
  const minimum = {
    // Native window buttons, two compact actions, gap and trailing padding.
    roomWidth: Math.max(workspaceViewRanges.roomWidth.min * scale, nativeTitlebar ? 80 + 68 * scale : 0),
    previewWidth: workspaceViewRanges.previewWidth.min * scale,
    filesWidth: workspaceViewRanges.filesWidth.min * scale,
  };
  const base = CHAT_MIN * scale + (rooms ? minimum.roomWidth + 1 : 0);
  const preview = !compact && requested.preview && available >= base + minimum.previewWidth + 1;
  const files = !compact && requested.files && (!requested.preview || preview) &&
    available >= base + (preview ? minimum.previewWidth + 1 : 0) + minimum.filesWidth + 1;
  const fitted = {
    roomWidth: rooms ? Math.max(widths.roomWidth * scale, minimum.roomWidth) : 0,
    previewWidth: preview ? widths.previewWidth * scale : 0,
    filesWidth: files ? widths.filesWidth * scale : 0,
  };
  const dividers = Number(rooms) + Number(preview) + Number(files);
  const contentWidth = available - dividers;
  let excess = Math.max(0, CHAT_MIN * scale + fitted.roomWidth +
    fitted.previewWidth + fitted.filesWidth - contentWidth);
  for (const pane of ["filesWidth", "previewWidth", "roomWidth"] as const) {
    if (fitted[pane] === 0) continue;
    const reduce = Math.min(excess, fitted[pane] - minimum[pane]);
    fitted[pane] -= reduce;
    excess -= reduce;
  }
  return { compact, rooms, preview, files, fitted, contentWidth, minimum };
}

export function useWorkspacePanels(
  root: RefObject<HTMLElement | null>,
  requested: { rooms: boolean; preview: boolean; files: boolean },
) {
  const view = useWorkspaceViewStore(useShallow((state) => ({
    roomWidth: state.roomWidth,
    previewWidth: state.previewWidth,
    filesWidth: state.filesWidth,
    scale: state.uiScale / 100,
    ready: state.ready,
    collapsed: state.sidebarCollapsed,
    paneOrder: state.paneOrder,
    save: state.setView,
  })));
  const [{ mainWidth, dockWidth }, setWidth] = useState({ mainWidth: 0, dockWidth: 0 });
  const [nativeTitlebar, setNativeTitlebar] = useState(false);
  const grid = useWorkspaceGridHost();
  useLayoutEffect(() => {
    const element = root.current;
    if (!element) return;
    setNativeTitlebar((window as Window & {
      agentKitDesktop?: { nativeTitlebar?: boolean };
    }).agentKitDesktop?.nativeTitlebar === true);
    const frame = element.closest<HTMLElement>("[data-workspace-grid-frame]");
    const measure = () => {
      const hasOtherTools = grid && Array.from(grid.children).some((panel) => {
        const kind = (panel as HTMLElement).dataset.workspacePane;
        return kind !== "preview" && kind !== "files";
      });
      // A file in the grid must be able to reclaim its dock when the full frame grows.
      const mainWidth = element.clientWidth;
      const dockWidth = (hasOtherTools ? element : frame ?? element).clientWidth;
      setWidth((current) => current.mainWidth === mainWidth && current.dockWidth === dockWidth
        ? current : { mainWidth, dockWidth });
    };
    measure();
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure);
    observer?.observe(element);
    if (frame) observer?.observe(frame);
    const tools = grid && new MutationObserver(measure);
    if (grid) tools?.observe(grid, { childList: true });
    return () => { observer?.disconnect(); tools?.disconnect(); };
  }, [root, grid]);

  const { scale } = view;
  const roomsRequested = requested.rooms && !view.collapsed;
  const candidate = fitWorkspacePanels(dockWidth, scale, view, {
    ...requested, rooms: roomsRequested,
  }, nativeTitlebar);
  const fitsFiles = (!requested.preview || candidate.preview) && (!requested.files || candidate.files);
  const available = fitsFiles ? dockWidth : mainWidth;
  const layout = fitsFiles ? candidate : fitWorkspacePanels(available, scale, view, {
    rooms: roomsRequested, preview: false, files: false,
  }, nativeTitlebar);
  const geometry = [available, scale, layout.rooms, layout.preview, layout.files].join(":");
  const layoutKey = (preferences: Widths) =>
    [geometry, preferences.roomWidth, preferences.previewWidth, preferences.filesWidth].join(":");
  const key = layoutKey(view);
  const [override, setOverride] = useState<{ key: string; widths: Widths }>();
  const widths = override?.key === key ? override.widths : layout.fitted;

  const dockOrder = dockPaneOrder(view.paneOrder);

  function divider(pane: WorkspacePane) {
    const value = widths[pane];
    const range = workspaceViewRanges[pane];
    // The second docked pane trades width with the first; the first trades with chat.
    const [first, second] = dockOrder;
    const neighbor = pane === second && layout[first === "previewWidth" ? "preview" : "files"] ? first : null;
    const chatWidth = layout.contentWidth - widths.roomWidth - widths.previewWidth - widths.filesWidth;
    const min = Math.max(layout.minimum[pane], neighbor
      ? value + widths[neighbor] - workspaceViewRanges[neighbor].max * scale
      : 0);
    const max = Math.max(min, Math.min(range.max * scale, value + Math.max(0, neighbor
      ? widths[neighbor] - layout.minimum[neighbor]
      : chatWidth - CHAT_MIN * scale)));

    return {
      geometry,
      value, min, max, scale,
      defaultWidth: workspaceViewDefaults[pane] * scale,
      growsRight: pane === "roomWidth",
      disabled: !view.ready || max <= min,
      resize(next: number, commit: boolean) {
        const nextWidths = { ...widths, [pane]: next };
        if (neighbor) nextWidths[neighbor] -= next - value;
        if (!commit) {
          setOverride({ key, widths: nextWidths });
          return;
        }
        const preferences = { [pane]: Math.round(next / scale) };
        if (neighbor) preferences[neighbor] = Math.round(nextWidths[neighbor] / scale);
        setOverride({ key: layoutKey({ ...view, ...preferences }), widths: nextWidths });
        view.save(preferences);
      },
    };
  }

  return { ...layout, widths, divider, dockOrder };
}
