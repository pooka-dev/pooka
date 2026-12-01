import { useEffect, useRef, type RefObject } from "react";

/** Escape closes only the innermost open layer, so the handler stops the key once it acts. */
export function useEscape(target: RefObject<HTMLElement | null>, onEscape: () => void, enabled = true) {
  const handler = useRef(onEscape);
  useEffect(() => {
    handler.current = onEscape;
  });
  useEffect(() => {
    const element = target.current;
    if (!element || !enabled) return;
    const listener = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented) return;
      event.preventDefault();
      handler.current();
    };
    element.addEventListener("keydown", listener);
    return () => element.removeEventListener("keydown", listener);
  }, [target, enabled]);
}
