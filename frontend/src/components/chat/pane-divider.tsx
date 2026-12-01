"use client";

import { useLayoutEffect, useRef, type PointerEvent } from "react";
import styles from "./conversation-layout.module.css";

type Resize = (value: number, commit: boolean) => void;
type Drag = {
  pointer: number;
  startX: number;
  startWidth: number;
  width: number;
  frame: number;
  resize: Resize;
};

export function PaneDivider({
  label, controls, value, min, max, scale, defaultWidth, growsRight, disabled, resize, geometry,
}: {
  label: string;
  controls: string;
  value: number;
  min: number;
  max: number;
  scale: number;
  defaultWidth: number;
  growsRight: boolean;
  disabled: boolean;
  resize: Resize;
  geometry: string;
}) {
  const drag = useRef<Drag | null>(null);
  const direction = growsRight ? 1 : -1;
  const clamp = (width: number) => Math.max(min, Math.min(max, width));

  useLayoutEffect(() => () => {
    if (!drag.current) return;
    cancelAnimationFrame(drag.current.frame);
    drag.current = null;
    document.documentElement.removeAttribute("data-workspace-resizing");
  }, [geometry]);

  function finish(commit: boolean) {
    const state = drag.current;
    if (!state) return;
    drag.current = null;
    cancelAnimationFrame(state.frame);
    document.documentElement.removeAttribute("data-workspace-resizing");
    state.resize(commit ? state.width : state.startWidth, commit && state.width !== state.startWidth);
  }

  function move(event: PointerEvent<HTMLDivElement>) {
    const state = drag.current;
    if (!state || state.pointer !== event.pointerId) return;
    state.width = clamp(state.startWidth + (event.clientX - state.startX) * direction);
    if (state.frame) return;
    state.frame = requestAnimationFrame(() => {
      state.frame = 0;
      state.resize(state.width, false);
    });
  }

  return (
    // eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions -- A focusable ARIA separator is an interactive splitter.
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label={label}
      aria-controls={controls}
      aria-valuemin={Math.round(min / scale)}
      aria-valuemax={Math.round(max / scale)}
      aria-valuenow={Math.round(value / scale)}
      aria-disabled={disabled || undefined}
      tabIndex={disabled ? -1 : 0}
      className={styles.divider}
      onPointerDown={(event) => {
        if (disabled || event.button !== 0 || drag.current) return;
        event.currentTarget.focus({ preventScroll: true });
        event.currentTarget.setPointerCapture(event.pointerId);
        drag.current = { pointer: event.pointerId, startX: event.clientX, startWidth: value, width: value, frame: 0, resize };
        document.documentElement.setAttribute("data-workspace-resizing", "");
      }}
      onPointerMove={move}
      onPointerUp={(event) => {
        if (drag.current?.pointer === event.pointerId) finish(true);
      }}
      onPointerCancel={() => finish(false)}
      onLostPointerCapture={() => finish(false)}
      onDoubleClick={() => { if (!disabled) resize(clamp(defaultWidth), true); }}
      onKeyDown={(event) => {
        if (event.key === "Escape" && drag.current) {
          event.preventDefault();
          event.stopPropagation();
          finish(false);
          return;
        }
        if (disabled || drag.current) return;
        const step = (event.shiftKey ? 32 : 8) * scale * direction;
        const target = { ArrowLeft: value - step, ArrowRight: value + step, Home: min, End: max }[event.key];
        if (target === undefined) return;
        event.preventDefault();
        const next = clamp(target);
        if (next !== value) resize(next, true);
      }}
    >
      <span aria-hidden="true" />
    </div>
  );
}
