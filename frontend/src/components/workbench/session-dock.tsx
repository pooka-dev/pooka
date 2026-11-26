"use client";

import { createContext, useContext, useEffect, useState, type RefObject } from "react";

/** The chat row's right-hand detail slot. `wide` when chat (~480px) and panel (~360px) both fit. */
export interface SessionDock {
  node: HTMLElement | null;
  wide: boolean;
}

export const SessionDockContext = createContext<SessionDock>({ node: null, wide: false });

export function useSessionDock() {
  return useContext(SessionDockContext);
}

const CHAT_MIN = 480;
const PANEL_MIN = 360;

/** Track whether the element can hold the chat and the docked session panel side by side. */
export function useWideEnough(ref: RefObject<HTMLElement | null>) {
  const [wide, setWide] = useState(false);
  useEffect(() => {
    const element = ref.current;
    if (!element || typeof ResizeObserver === "undefined") return;
    const measure = () => setWide(element.getBoundingClientRect().width >= CHAT_MIN + PANEL_MIN);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [ref]);
  return wide;
}
