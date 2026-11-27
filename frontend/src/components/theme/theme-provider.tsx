"use client";

import { useEffect } from "react";
import { initializeWorkspaceView, useWorkspaceViewStore } from "@/stores/workspace-view-store";

const chatFonts = {
  app: "var(--font-body)",
  systemSans: "system-ui, sans-serif",
  systemSerif: 'ui-serif, Georgia, "AppleMyungjo", Batang, serif',
};

interface ThemeProviderProps {
  children: React.ReactNode;
}

export function ThemeProvider({ children }: ThemeProviderProps) {
  const theme = useWorkspaceViewStore((state) => state.theme);
  const uiScale = useWorkspaceViewStore((state) => state.uiScale);
  const chatFont = useWorkspaceViewStore((state) => state.chatFont);
  const chatSize = useWorkspaceViewStore((state) => state.chatSize);

  useEffect(() => {
    void initializeWorkspaceView();
  }, []);

  useEffect(() => {
    const root = document.documentElement;
    const mediaQuery = window.matchMedia("(prefers-color-scheme: dark)");
    const apply = () => {
      const resolvedTheme = theme === "system" ? (mediaQuery.matches ? "dark" : "light") : theme;
      root.classList.remove("light", "dark");
      root.classList.add(resolvedTheme);
      root.style.colorScheme = resolvedTheme;
    };
    apply();
    if (theme !== "system") return;
    mediaQuery.addEventListener("change", apply);
    return () => mediaQuery.removeEventListener("change", apply);
  }, [theme]);

  useEffect(() => {
    const root = document.documentElement;
    root.style.setProperty("--pooka-ui-scale", uiScale + "%");
    root.style.setProperty("--pooka-chat-font", chatFonts[chatFont]);
    root.style.setProperty("--pooka-chat-size", Number(chatSize) / 16 + "rem");
  }, [uiScale, chatFont, chatSize]);

  return <>{children}</>;
}
