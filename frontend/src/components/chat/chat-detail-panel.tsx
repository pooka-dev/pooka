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
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { DialogOverlay } from "@/components/ui/dialog";
import styles from "./conversation-layout.module.css";

interface ChatDetailPanelProps {
  title: string;
  subtitle?: string;
  width?: number;
  panelId?: string;
  docked: boolean;
  parked?: boolean;
  centered?: boolean;
  closeLabel: string;
  invoker?: HTMLElement | null;
  onClose: () => void | boolean;
  actions?: ReactNode;
  children: ReactNode;
}

export function ChatDetailPanel({
  title,
  subtitle,
  width = 360,
  panelId,
  docked,
  parked = false,
  centered,
  closeLabel,
  invoker,
  onClose,
  actions,
  children,
}: ChatDetailPanelProps) {
  const titleId = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  const sidebar = useRef<HTMLElement>(null);
  const opener = useRef<HTMLElement | null>(null);
  const openerCaptured = useRef(false);
  const isDocked = useRef(docked);
  const { host, parking, attachBody, bodyFocus } = useReadingBody();

  useLayoutEffect(() => {
    if (!parked) return;
    attachBody(null);
    if (bodyFocus.current) requestAnimationFrame(() => {
      if (document.activeElement === document.body)
        opener.current?.focus({ preventScroll: true });
    });
  }, [attachBody, bodyFocus, parked]);

  const focusReader = useCallback(() => {
    const target = bodyFocus.current;
    if (target?.isConnected && host?.contains(target)) {
      target.focus({ preventScroll: true });
    } else {
      heading.current?.focus({ preventScroll: true });
    }
    bodyFocus.current = null;
  }, [bodyFocus, host]);

  useLayoutEffect(() => {
    isDocked.current = docked;
    const opening = !openerCaptured.current;
    if (opening) {
      openerCaptured.current = true;
      opener.current =
        document.activeElement instanceof HTMLElement ? document.activeElement : null;
    }
    if (invoker) opener.current = invoker;
    if (docked && !parked) {
      const active = document.activeElement;
      if (opening || (bodyFocus.current && (active === document.body || host?.contains(active))))
        focusReader();
      else bodyFocus.current = null;
    }
  }, [bodyFocus, docked, focusReader, host, invoker, parked]);

  const close = useCallback(() => {
    if (onClose() === false) return;
    requestAnimationFrame(() => {
      const trigger = opener.current?.isConnected
        ? opener.current
        : document.querySelector<HTMLElement>("[data-chat-room-heading]");
      trigger?.focus({ preventScroll: true });
    });
  }, [onClose]);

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
  }, [close, docked]);

  const headingClass =
    docked ? "min-w-0 truncate text-sm font-semibold outline-none"
      : "text-heading max-h-[32dvh] min-w-0 overflow-y-auto wrap-anywhere outline-none";
  const content = (
    <>
      <header data-workspace-toolbar={docked ? "panel" : undefined}
        className={docked ? `${styles.toolbar} flex shrink-0 items-center gap-2 px-3`
          : "min-h-bar flex shrink-0 flex-wrap items-center justify-between gap-2 border-b px-3 py-2"}>
        <div className={docked ? "flex min-w-0 flex-1 items-baseline gap-2" : "min-w-0 flex-1"}>
          {docked ? (
            <h2 ref={heading} id={titleId} tabIndex={-1} title={title} className={headingClass}>
              {title}
            </h2>
          ) : (
            <DialogPrimitive.Title
              ref={heading}
              tabIndex={-1}
              title={title}
              className={headingClass}
            >
              {title}
            </DialogPrimitive.Title>
          )}
          {subtitle && <p title={subtitle} className={docked
            ? "text-meta text-muted-foreground min-w-0 truncate"
            : "text-meta text-muted-foreground wrap-anywhere"}>{subtitle}</p>}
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
    </>
  );

  return (
    <>
      <div ref={parking} hidden aria-hidden="true" />
      {!parked && (docked ? (
        <aside
          ref={sidebar}
          id={panelId}
          className="bg-background relative flex min-h-0 min-w-0 shrink-0 flex-col"
          aria-labelledby={titleId}
          style={{ width }}
        >
          {content}
        </aside>
      ) : (
        <DialogPrimitive.Root open onOpenChange={(open) => {
          if (!open && !isDocked.current) close();
        }}>
          <DialogPrimitive.Portal>
            <DialogOverlay />
            <DialogPrimitive.Content
              aria-describedby={undefined}
              className={centered
                ? "bg-background shadow-dialog rounded-dialog fixed inset-0 z-50 m-auto flex h-[min(82dvh,44rem)] w-[calc(100%_-_1.5rem)] max-w-lg flex-col border"
                : `${styles.rightSheet} bg-background fixed inset-y-0 right-0 z-50 flex w-full max-w-lg flex-col border-l`}
              onOpenAutoFocus={(event) => {
                event.preventDefault();
                focusReader();
              }}
              onCloseAutoFocus={(event) => event.preventDefault()}
              onEscapeKeyDown={(event) => {
                if (event.isComposing) event.preventDefault();
              }}
            >
              {content}
            </DialogPrimitive.Content>
          </DialogPrimitive.Portal>
        </DialogPrimitive.Root>
      ))}
      {host && createPortal(children, host)}
    </>
  );
}

type MovableContainer = HTMLDivElement & {
  moveBefore?: (node: Node, child: Node | null) => void;
};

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

  // Keep the viewer mounted when Radix's modal shell replaces the dock or vice versa.
  const attachBody = useCallback(
    (slot: MovableContainer | null) => {
      const destination: MovableContainer | null = slot ?? parking.current;
      if (!host || !destination || host.parentElement === destination) return;
      if (!slot) {
        const active = document.activeElement;
        bodyFocus.current = active instanceof HTMLElement && host.contains(active) ? active : null;
        readOffsets.current = Array.from(host.querySelectorAll("*"))
          .filter((element) => element.scrollLeft || element.scrollTop)
          .map((element) => [element, element.scrollLeft, element.scrollTop]);
      }
      if (destination.moveBefore && destination.isConnected && host.isConnected) {
        destination.moveBefore(host, null);
      } else {
        destination.appendChild(host);
      }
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
