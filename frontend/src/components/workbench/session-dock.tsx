"use client";

import { createContext, useContext, useEffect, useState, type RefObject } from "react";

export interface SessionDock {
  wide: boolean;
  availableWidth?: number;
}

export const SessionDockContext = createContext<SessionDock>({ wide: false });

export function useSessionDock() {
  return useContext(SessionDockContext);
}

const PANEL_MIN = 360;

/** Measure the right-hand space available after preserving a 30rem chat column. */
export function useDetailWidth(ref: RefObject<HTMLElement | null>) {
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const element = ref.current;
    if (!element || typeof ResizeObserver === "undefined") return;
    const measure = () => {
      const rootFont = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
      setWidth(Math.max(0, Math.floor(element.getBoundingClientRect().width - 30 * rootFont)));
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [ref]);
  return { width, wide: width >= PANEL_MIN };
}
