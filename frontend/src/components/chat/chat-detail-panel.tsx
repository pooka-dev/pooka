"use client";

import {
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useWorkspaceGridHost, useWorkspaceLayout } from "@/components/layout/workspace-grid";
import styles from "./conversation-layout.module.css";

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

interface ChatDetailPanelProps {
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
  actions?: ReactNode;
  children: ReactNode;
}

export function ChatDetailPanel({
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
  actions,
  children,
}: ChatDetailPanelProps) {
  const titleId = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  const sidebar = useRef<HTMLElement>(null);
  const opener = useRef<HTMLElement | null>(null);
  const openerCaptured = useRef(false);
  const grid = useWorkspaceGridHost();
  const { showWork } = useWorkspaceLayout();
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

  const close = useCallback(() => {
    if (onClose() === false) return;
    requestAnimationFrame(() => returnPanelFocus(opener.current, returnFocus));
  }, [onClose, returnFocus]);

  useEffect(() => {
    const region = sidebar.current;
    if (!region) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented || event.isComposing) return;
      event.preventDefault();
      close();
    };
    region.addEventListener("keydown", onKey);
    return () => region.removeEventListener("keydown", onKey);
  }, [close, docked, grid]);

  const surface = (
    <aside ref={sidebar} id={panelId} aria-labelledby={titleId} data-text-area="panel"
      className="bg-background relative flex min-h-0 min-w-0 shrink-0 flex-col overflow-clip"
      style={docked ? { width } : undefined}>
      <header data-workspace-toolbar="panel"
        className={`${styles.toolbar} flex shrink-0 items-center gap-2 px-3`}>
        <div className="flex min-w-0 flex-1 items-baseline gap-2">
          <h2 ref={heading} id={titleId} tabIndex={-1} title={title}
            className="min-w-0 truncate text-sm font-semibold outline-none">{title}</h2>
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
