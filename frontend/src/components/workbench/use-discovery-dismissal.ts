"use client";

import { useCallback, useEffect, useRef } from "react";
import { dismissDiscovered, type ExtensionItem } from "@/api/extensions-catalog";

/**
 * Defers the discovered items the auto-discovery card showed when the user sends instead (F3.4).
 * Nothing is dismissed unless the card was on screen, and items that failed to enable stay listed.
 */
export function useDiscoveryDismissal(discovered: readonly ExtensionItem[] | undefined) {
  const slugsRef = useRef<string[]>([]);
  const activeRef = useRef(false);
  const handledRef = useRef(false);
  const unmountGenRef = useRef(0);
  slugsRef.current = (discovered ?? []).filter((item) => !item.failure_reason).map((item) => item.slug);

  const setCardShown = useCallback((shown: boolean) => {
    activeRef.current = shown;
  }, []);

  const dismissShown = useCallback(() => {
    if (handledRef.current || !activeRef.current) return;
    const slugs = slugsRef.current;
    if (!slugs.length) return;
    handledRef.current = true;
    activeRef.current = false;
    void dismissDiscovered(slugs).catch(() => {});
  }, []);

  useEffect(() => {
    unmountGenRef.current += 1;
    const gen = unmountGenRef.current;
    return () => {
      const slugs = activeRef.current && !handledRef.current ? [...slugsRef.current] : [];
      if (!slugs.length) return;
      // Defer by one microtask: React StrictMode's synchronous remount increments unmountGenRef before it runs.
      queueMicrotask(() => {
        if (unmountGenRef.current !== gen || handledRef.current) return;
        handledRef.current = true;
        activeRef.current = false;
        void dismissDiscovered(slugs).catch(() => {});
      });
    };
  }, [dismissShown]);

  return { setCardShown, dismissShown };
}
