"use client";

import {
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useWorkspaceGridHost, useWorkspaceLayout, useWorkspacePanes } from "@/components/layout/workspace-grid";
import type { WorkspacePaneKind } from "@/components/layout/workspace-panes";
import { useWorkspaceText } from "@/lib/workspace-copy";
import styles from "./conversation-layout.module.css";
import { PaneDivider } from "./pane-divider";
import { PaneGrip } from "./pane-grip";

/** Focuses the control that opened a panel or replaced it, else the room or schedule heading, else main. */
export function returnPanelFocus(
  opener: HTMLElement | null | undefined,
  returnFocus?: () => HTMLElement | null | undefined,
) {
  (opener?.isConnected ? opener : returnFocus?.())?.focus({ preventScroll: true });
  // main encloses the headings, so try them first; a hidden heading does not take focus.
  const fallbacks = [
    ...document.querySelectorAll<HTMLElement>("[data-chat-room-heading], [data-schedule-heading]"),
    document.querySelector<HTMLElement>("main"),
  ];
  for (const target of fallbacks) {
    if (document.activeElement !== document.body) break;
    target?.focus({ preventScroll: true });
  }
}

/** One open panel per kind, so saved order and widths name a single pane. */
const openPanes = new Map<WorkspacePaneKind, { replace: () => void | boolean }>();

interface ChatDetailPanelProps {
  /** Kind whose order and grid width are saved, such as `document` or `preview`. */
  pane: WorkspacePaneKind;
  title: string;
  subtitle?: string;
  width?: number;
  panelId?: string;
  docked?: boolean;
  focusOnOpen?: boolean;
  closeLabel: string;
  invoker?: HTMLElement | null;
  /** Control that takes focus on close when the opener has left the page, such as a button that replaced it. */
  returnFocus?: () => HTMLElement | null | undefined;
  onClose: () => void | boolean;
  /**
   * Called instead of `onClose` when a newer panel of the same kind replaces this one, so the
   * owner can keep a draft. Return false, like `onClose`, to keep this panel open.
   */
  onReplace?: () => void | boolean;
  actions?: ReactNode;
  children: ReactNode;
}

export function ChatDetailPanel({
  pane,
  title,
  subtitle,
  width = 360,
  panelId,
  docked = false,
  focusOnOpen = true,
  closeLabel,
  invoker,
  returnFocus,
  onClose,
  onReplace,
  actions,
  children,
}: ChatDetailPanelProps) {
  const titleId = useId();
  const surfaceId = useId();
  const ui = useWorkspaceText();
  const heading = useRef<HTMLHeadingElement>(null);
  const sidebar = useRef<HTMLElement>(null);
  const opener = useRef<HTMLElement | null>(null);
  const openerCaptured = useRef(false);
  const grid = useWorkspaceGridHost();
  const { showWork, arrangement } = useWorkspaceLayout();
  const panes = useWorkspacePanes();
  const inGrid = !docked && !!grid;
  const { arrange } = panes;
  const { host, parking, attachBody, bodyFocus } = useReadingBody();

  const focusReader = useCallback(() => {
    const target = bodyFocus.current;
    if (target?.isConnected && host?.contains(target)) {
      target.focus({ preventScroll: true });
    } else {
      heading.current?.focus();
    }
    bodyFocus.current = null;
  }, [bodyFocus, host]);

  useLayoutEffect(() => {
    const opening = !openerCaptured.current;
    if (opening) {
      openerCaptured.current = true;
      opener.current =
        document.activeElement instanceof HTMLElement ? document.activeElement : null;
      if (focusOnOpen) showWork();
    }
    if (invoker) opener.current = invoker;
    const active = document.activeElement;
    if ((opening && focusOnOpen) || (bodyFocus.current && (active === document.body || host?.contains(active)))) {
      focusReader();
      // A one-at-a-time window shows the work only after this commit, so focus once more when it is visible.
      if (opening && !sidebar.current?.contains(document.activeElement))
        requestAnimationFrame(() => {
          if (!sidebar.current?.contains(document.activeElement)) heading.current?.focus();
        });
    } else bodyFocus.current = null;
  }, [bodyFocus, docked, focusOnOpen, focusReader, grid, host, invoker, showWork]);

  useLayoutEffect(() => {
    if (inGrid) arrange();
  }, [inGrid, arrange]);

  const close = useCallback(() => {
    if (onClose() === false) return;
    requestAnimationFrame(() => returnPanelFocus(opener.current, returnFocus));
  }, [onClose, returnFocus]);

  const latest = useRef({ close, replace: onReplace ?? onClose });
  useLayoutEffect(() => {
    latest.current = { close, replace: onReplace ?? onClose };
  });
  // A newer panel of the same kind replaces this one, through the same guard as closing it.
  // If the earlier panel keeps unsaved work open, the newer one closes instead, so one pane per
  // kind stays open and its saved width and order stay unambiguous.
  useLayoutEffect(() => {
    if (openPanes.get(pane)?.replace() === false) {
      latest.current.close();
      return;
    }
    const entry = { replace: () => latest.current.replace() };
    openPanes.set(pane, entry);
    return () => {
      if (openPanes.get(pane) === entry) openPanes.delete(pane);
    };
  }, [pane]);

  useEffect(() => {
    const region = sidebar.current;
    if (!region) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented || event.isComposing) return;
      // Escape during a pane move cancels the move, not the panel.
      if (document.documentElement.hasAttribute("data-workspace-moving") ||
        (event.target instanceof Element && event.target.closest("[data-pane-grip][data-pressed]"))) return;
      event.preventDefault();
      close();
    };
    region.addEventListener("keydown", onKey);
    return () => region.removeEventListener("keydown", onKey);
  }, [close, docked, grid]);

  const id = panelId ?? surfaceId;
  const gridWidth = inGrid ? panes.width(pane) : undefined;
  const divider = inGrid ? panes.divider(pane) : null;
  const aside = (
    <aside ref={sidebar} id={id} aria-labelledby={titleId}
      data-workspace-pane={inGrid ? undefined : pane}
      className={`${inGrid ? "flex-1" : `${styles.pane} shrink-0`} bg-background relative flex min-h-0 min-w-0 flex-col overflow-clip`}
      style={docked ? { width } : undefined}>
      <header data-workspace-toolbar="panel"
        className={`${styles.toolbar} flex shrink-0 items-center gap-2 ps-1 pe-3`}>
        <PaneGrip kind={pane} title={title} axis={inGrid && arrangement !== "side" ? "y" : "x"} />
        <div className="flex min-w-0 flex-1 items-baseline gap-2">
          <h2 ref={heading} id={titleId} tabIndex={-1} title={title}
            className="min-w-0 truncate text-heading outline-none">{title}</h2>
          {subtitle && <p title={subtitle} className="text-meta text-muted-foreground min-w-0 truncate">{subtitle}</p>}
        </div>
        <div className="flex shrink-0 items-center gap-1">
          {actions}
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            onClick={close}
            aria-label={closeLabel}
          >
            <X aria-hidden="true" />
          </Button>
        </div>
      </header>
      <div ref={attachBody} className="flex min-h-0 min-w-0 flex-1 flex-col" />
    </aside>
  );
  const surface = inGrid ? (
    <div data-workspace-pane={pane} className={`${styles.pane} flex min-h-0 min-w-0`}
      style={gridWidth === undefined ? undefined : { "--workspace-pane-width": `${gridWidth + 1}px` } as CSSProperties}>
      {divider && <PaneDivider label={ui("{0} 너비 조절", [title])} controls={id} {...divider} />}
      {aside}
    </div>
  ) : aside;

  return (
    <>
      <div ref={parking} hidden aria-hidden="true" />
      {docked || !grid ? surface : createPortal(surface, grid)}
      {host && createPortal(children, host)}
    </>
  );
}

function useReadingBody() {
  const [host] = useState(() => {
    if (typeof document === "undefined") return null;
    const node = document.createElement("div");
    node.className = "flex min-h-0 min-w-0 flex-1 flex-col";
    return node;
  });
  const parking = useRef<HTMLDivElement>(null);
  const bodyFocus = useRef<HTMLElement | null>(null);
  const readOffsets = useRef<Array<[Element, number, number]>>([]);

  // Preserve the viewer while it moves between the resized dock and the work grid. A plain move,
  // not `moveBefore`: moving a viewer that holds an iframe crashed the Electron 45 renderer.
  const attachBody = useCallback(
    (slot: HTMLDivElement | null) => {
      const destination: HTMLDivElement | null = slot ?? parking.current;
      if (!host || !destination || host.parentElement === destination) return;
      if (!slot) {
        const active = document.activeElement;
        bodyFocus.current = active instanceof HTMLElement && host.contains(active) ? active : null;
        readOffsets.current = Array.from(host.querySelectorAll("*"))
          .filter((element) => element.scrollLeft || element.scrollTop)
          .map((element) => [element, element.scrollLeft, element.scrollTop]);
      }
      destination.appendChild(host);
      if (slot) {
        for (const [element, left, top] of readOffsets.current) {
          element.scrollLeft = left;
          element.scrollTop = top;
        }
        readOffsets.current = [];
      }
    },
    [host],
  );

  return { host, parking, attachBody, bodyFocus };
}
