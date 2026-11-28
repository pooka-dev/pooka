"use client";

import { useSyncExternalStore } from "react";

const darkQuery = "(prefers-color-scheme: dark)";

function subscribe(callback: () => void) {
  const query = window.matchMedia(darkQuery);
  query.addEventListener("change", callback);
  return () => query.removeEventListener("change", callback);
}

function prefersDark() {
  return window.matchMedia(darkQuery).matches;
}

export function useColorScheme(preference: "light" | "dark" | "system") {
  const systemDark = useSyncExternalStore(subscribe, prefersDark, () => false);
  return preference === "system" ? (systemDark ? "dark" : "light") : preference;
}
