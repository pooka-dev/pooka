import {
  workspaceDockPanes,
  workspacePaneRanges,
  workspaceViewDefaults,
  workspaceViewRanges,
  type WorkspaceGridPaneKind,
  type WorkspacePaneKind,
  type WorkspaceView,
} from "@/stores/workspace-view-store";

export type { WorkspaceGridPaneKind, WorkspacePaneKind };

/** Room list (200) and chat (440) keep their minimum widths beside the work grid at 100% interface size. */
export const WORKSPACE_CHAT_PAGE_MIN = 640;
export const WORKSPACE_MAIN_MIN = 440;

type PaneWidthView = Pick<WorkspaceView, "paneWidths" | "previewWidth" | "filesWidth">;

function dockField(kind: WorkspacePaneKind) {
  return Object.hasOwn(workspaceDockPanes, kind)
    ? workspaceDockPanes[kind as keyof typeof workspaceDockPanes] as "previewWidth" | "filesWidth"
    : null;
}

/** Width limits and default at 100% interface size. */
export function paneRange(kind: WorkspacePaneKind): { min: number; max: number; default: number } {
  const field = dockField(kind);
  if (field) return { ...workspaceViewRanges[field], default: workspaceViewDefaults[field] };
  return Object.hasOwn(workspacePaneRanges, kind)
    ? workspacePaneRanges[kind as WorkspaceGridPaneKind]
    : workspacePaneRanges.share;
}

export function paneWidthPreference(view: PaneWidthView, kind: WorkspacePaneKind) {
  const field = dockField(kind);
  if (field) return view[field];
  return view.paneWidths?.[kind as WorkspaceGridPaneKind] ?? paneRange(kind).default;
}

export function paneWidthChange(view: PaneWidthView, kind: WorkspacePaneKind, width: number): Partial<WorkspaceView> {
  const range = paneRange(kind);
  const value = Math.max(range.min, Math.min(range.max, Math.round(width)));
  const field = dockField(kind);
  if (field) return { [field]: value };
  if (!Object.hasOwn(workspacePaneRanges, kind)) return {};
  return { paneWidths: { ...view.paneWidths, [kind]: value } };
}

/**
 * Fits side-by-side grid panes into the width left beside the main column. Each pane keeps
 * its saved width within its range; when they do not fit, the last panes shrink first down to
 * their minimum, and the work grid scrolls if even the minimums do not fit.
 */
export function fitGridPanes(available: number, scale: number, kinds: WorkspacePaneKind[], view: PaneWidthView) {
  const widths = new Map<WorkspacePaneKind, number>();
  const minimum = new Map<WorkspacePaneKind, number>();
  for (const kind of kinds) {
    const range = paneRange(kind);
    const preferred = Math.max(range.min, Math.min(range.max, paneWidthPreference(view, kind)));
    widths.set(kind, preferred * scale);
    minimum.set(kind, range.min * scale);
  }
  const dividers = kinds.length;
  let excess = Math.max(0, [...widths.values()].reduce((sum, width) => sum + width, 0) + dividers - available);
  for (const kind of [...kinds].reverse()) {
    if (excess <= 0) break;
    const reduce = Math.min(excess, widths.get(kind)! - minimum.get(kind)!);
    widths.set(kind, widths.get(kind)! - reduce);
    excess -= reduce;
  }
  const total = [...widths.values()].reduce((sum, width) => sum + width, 0) + dividers;
  return { widths, minimum, total, slack: Math.max(0, available - total) };
}

/**
 * Moves one visible pane to a position among the visible panes and keeps the saved
 * position of panes that are closed now.
 */
export function reorderPanes(
  stored: readonly WorkspacePaneKind[],
  visible: readonly WorkspacePaneKind[],
  kind: WorkspacePaneKind,
  target: number,
): WorkspacePaneKind[] {
  const from = visible.indexOf(kind);
  if (from < 0) return [...stored];
  const next = visible.filter((item) => item !== kind);
  next.splice(Math.max(0, Math.min(next.length, target)), 0, kind);
  const full = [...stored, ...visible.filter((item) => !stored.includes(item))];
  let slot = 0;
  return full.map((item) => (visible.includes(item) ? next[slot++]! : item));
}

/** Sorts panes by the saved order; panes without a saved position keep their opening order at the end. */
export function orderPanes<T>(items: readonly T[], kindOf: (item: T) => WorkspacePaneKind | undefined, order: readonly WorkspacePaneKind[]) {
  const rank = (item: T) => {
    const index = order.indexOf(kindOf(item) as WorkspacePaneKind);
    return index < 0 ? order.length : index;
  };
  return items.map((item, index) => ({ item, index }))
    .sort((a, b) => rank(a.item) - rank(b.item) || a.index - b.index)
    .map(({ item }) => item);
}

export function paneKindOf(element: Element): WorkspacePaneKind | undefined {
  return (element as HTMLElement).dataset?.workspacePane as WorkspacePaneKind | undefined;
}

/**
 * Reorders the grid's pane nodes in place. A plain move, like the grid host, so a moved
 * preview reloads its iframe; focus and scroll offsets inside the moved pane are restored.
 */
export function arrangePaneNodes(host: HTMLElement, order: readonly WorkspacePaneKind[]) {
  const children = Array.from(host.children) as HTMLElement[];
  const sorted = orderPanes(children, paneKindOf, order);
  sorted.forEach((node, index) => {
    const current = host.children[index];
    if (current === node) return;
    const active = document.activeElement;
    const focused = active instanceof HTMLElement && node.contains(active) ? active : null;
    const offsets = Array.from(node.querySelectorAll("*"))
      .filter((element) => element.scrollLeft || element.scrollTop)
      .map((element) => [element, element.scrollLeft, element.scrollTop] as const);
    host.insertBefore(node, current ?? null);
    for (const [element, left, top] of offsets) {
      element.scrollLeft = left;
      element.scrollTop = top;
    }
    if (focused?.isConnected) focused.focus({ preventScroll: true });
  });
}
