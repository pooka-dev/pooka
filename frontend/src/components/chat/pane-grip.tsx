"use client";

import { useId, useLayoutEffect, useRef, useState, type PointerEvent } from "react";
import { GripVertical } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useWorkspacePanes } from "@/components/layout/workspace-grid";
import { paneKindOf, type WorkspacePaneKind } from "@/components/layout/workspace-panes";
import { useWorkspaceText } from "@/lib/workspace-copy";

const DRAG_THRESHOLD = 4;
const EARLIER = new Set(["ArrowLeft", "ArrowUp"]);
const LATER = new Set(["ArrowRight", "ArrowDown"]);

type Drag = {
  pointer: number;
  start: number;
  moved: boolean;
  target: number;
  from: number;
  panes: HTMLElement[];
  visible: WorkspacePaneKind[];
};

function siblingPanes(button: HTMLElement) {
  const pane = button.closest<HTMLElement>("[data-workspace-pane]");
  const panes = pane?.parentElement
    ? Array.from(pane.parentElement.children).filter((child): child is HTMLElement =>
      child instanceof HTMLElement && child.hasAttribute("data-workspace-pane"))
    : [];
  return { pane, panes, visible: panes.map((child) => paneKindOf(child)!) };
}

function clearDropMarks(panes: HTMLElement[]) {
  for (const pane of panes) {
    delete pane.dataset.paneDrop;
    delete pane.dataset.paneDragging;
  }
  document.documentElement.removeAttribute("data-workspace-moving");
}

/**
 * Moves a pane among its sibling panes: drag the grip, or focus it and use the arrow keys,
 * `Home` and `End`. The new order is saved per pane kind and announced by the frame.
 */
export function PaneGrip({ kind, title, axis }: { kind: WorkspacePaneKind; title: string; axis: "x" | "y" }) {
  const ui = useWorkspaceText();
  const { move, canMove } = useWorkspacePanes();
  const button = useRef<HTMLButtonElement>(null);
  const drag = useRef<Drag | null>(null);
  const [movable, setMovable] = useState(false);
  const hintId = useId();

  useLayoutEffect(() => {
    const element = button.current;
    const parent = element?.closest("[data-workspace-pane]")?.parentElement;
    if (!element || !parent) return;
    const measure = () => setMovable(siblingPanes(element).panes.length > 1);
    measure();
    if (typeof MutationObserver === "undefined") return;
    const observer = new MutationObserver(measure);
    observer.observe(parent, { childList: true });
    return () => observer.disconnect();
  }, []);

  useLayoutEffect(() => () => {
    if (drag.current) clearDropMarks(drag.current.panes);
    drag.current = null;
  }, []);

  const disabled = !canMove || !movable;
  const coordinate = (event: PointerEvent) => (axis === "x" ? event.clientX : event.clientY);

  function commit(visible: WorkspacePaneKind[], target: number) {
    move(kind, visible, target, title);
    // A docked pane re-renders in its new place; keep the grip focused for the next key press.
    requestAnimationFrame(() => {
      if (button.current?.isConnected && document.activeElement !== button.current)
        button.current.focus({ preventScroll: true });
    });
  }

  function finish(save: boolean) {
    const state = drag.current;
    if (!state) return;
    drag.current = null;
    button.current?.removeAttribute("data-pressed");
    clearDropMarks(state.panes);
    if (save && state.moved && state.target !== state.from) commit(state.visible, state.target);
  }

  return (
    <>
      <Button
        ref={button}
        type="button"
        variant="ghost"
        size="icon-sm"
        data-pane-grip
        aria-label={ui("{0} 패널 위치 이동", [title])}
        title={ui("드래그하거나 화살표 키로 패널 위치를 바꿉니다")}
        aria-keyshortcuts="ArrowLeft ArrowRight ArrowUp ArrowDown Home End"
        aria-describedby={hintId}
        aria-disabled={disabled || undefined}
        className="cursor-grab touch-none aria-disabled:cursor-default aria-disabled:opacity-50"
        onPointerDown={(event) => {
          if (disabled || event.button !== 0 || drag.current) return;
          const { pane, panes, visible } = siblingPanes(event.currentTarget);
          if (!pane) return;
          event.currentTarget.setPointerCapture(event.pointerId);
          event.currentTarget.setAttribute("data-pressed", "");
          const from = panes.indexOf(pane);
          drag.current = { pointer: event.pointerId, start: coordinate(event), moved: false, target: from, from, panes, visible };
        }}
        onPointerMove={(event) => {
          const state = drag.current;
          if (!state || state.pointer !== event.pointerId) return;
          const position = coordinate(event);
          if (!state.moved && Math.abs(position - state.start) < DRAG_THRESHOLD) return;
          if (!state.moved) {
            state.moved = true;
            state.panes[state.from]!.dataset.paneDragging = "";
            document.documentElement.setAttribute("data-workspace-moving", "");
          }
          const others = state.panes.filter((_, index) => index !== state.from);
          state.target = others.filter((pane) => {
            const rect = pane.getBoundingClientRect();
            return (axis === "x" ? rect.left + rect.width / 2 : rect.top + rect.height / 2) < position;
          }).length;
          for (const pane of others) delete pane.dataset.paneDrop;
          const marked = others[state.target] ?? others.at(-1);
          if (marked && state.target !== state.from) marked.dataset.paneDrop = others[state.target] ? "before" : "after";
        }}
        onPointerUp={(event) => {
          if (drag.current?.pointer === event.pointerId) finish(true);
        }}
        onPointerCancel={() => finish(false)}
        onLostPointerCapture={() => finish(false)}
        onKeyDown={(event) => {
          if (event.key === "Escape" && drag.current) {
            event.preventDefault();
            event.stopPropagation();
            finish(false);
            return;
          }
          if (disabled || drag.current || event.altKey || event.ctrlKey || event.metaKey) return;
          const { pane, panes, visible } = siblingPanes(event.currentTarget);
          if (!pane) return;
          const from = panes.indexOf(pane);
          const target = EARLIER.has(event.key) ? from - 1
            : LATER.has(event.key) ? from + 1
              : event.key === "Home" ? 0
                : event.key === "End" ? panes.length - 1 : undefined;
          if (target === undefined) return;
          event.preventDefault();
          if (target >= 0 && target < panes.length && target !== from) commit(visible, target);
        }}
      >
        <GripVertical aria-hidden="true" />
      </Button>
      <span id={hintId} hidden>{ui("화살표 키나 Home, End로 패널 순서를 바꿉니다. 드래그 중에는 Escape로 이동을 취소합니다.")}</span>
    </>
  );
}
