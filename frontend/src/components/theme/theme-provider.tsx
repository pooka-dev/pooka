"use client";

import { useEffect } from "react";
import { initializeWorkspaceView, useWorkspaceViewStore } from "@/stores/workspace-view-store";

function fontStack(value: string, fallback: string) {
  if (value === "app") return fallback;
  if (value === "systemSans") return "system-ui, sans-serif";
  if (value === "systemSerif") return 'ui-serif, Georgia, "AppleMyungjo", Batang, serif';
  return JSON.stringify(value) + ", " + fallback;
}

function foregroundFor(hex: string) {
  const linear = [1, 3, 5].map((start) => {
    const channel = Number.parseInt(hex.slice(start, start + 2), 16) / 255;
    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  });
  const luminance = linear[0]! * 0.2126 + linear[1]! * 0.7152 + linear[2]! * 0.0722;
  return luminance > 0.179 ? "#000000" : "#ffffff";
}

interface ThemeProviderProps {
  children: React.ReactNode;
}

export function ThemeProvider({ children }: ThemeProviderProps) {
  const theme = useWorkspaceViewStore((state) => state.theme);
  const accent = useWorkspaceViewStore((state) => state.accent);
  const uiScale = useWorkspaceViewStore((state) => state.uiScale);
  const uiFont = useWorkspaceViewStore((state) => state.uiFont);
  const chatFont = useWorkspaceViewStore((state) => state.chatFont);
  const chatSize = useWorkspaceViewStore((state) => state.chatSize);
  const lineHeight = useWorkspaceViewStore((state) => state.chatLineHeight);
  const roomWidth = useWorkspaceViewStore((state) => state.roomWidth);
  const roomRow = useWorkspaceViewStore((state) => state.density);
  const readingWidth = useWorkspaceViewStore((state) => state.readingWidth);
  const readingFullWidth = useWorkspaceViewStore((state) => state.readingFullWidth);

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
    const style = document.documentElement.style;
    if (accent === "default") {
      style.removeProperty("--primary");
      style.removeProperty("--primary-foreground");
    } else {
      style.setProperty("--primary", accent);
      style.setProperty("--primary-foreground", foregroundFor(accent));
    }
  }, [accent]);

  useEffect(() => {
    const root = document.documentElement;
    root.style.setProperty("--pooka-ui-scale", uiScale + "%");
    root.style.setProperty("--pooka-body-font", fontStack(uiFont, "var(--font-body)"));
    root.style.setProperty("--pooka-chat-font", fontStack(chatFont, "var(--pooka-body-font)"));
    root.style.setProperty("--pooka-chat-size", chatSize / 16 + "rem");
    root.style.setProperty("--pooka-chat-line-height", String(lineHeight / 100));
    root.style.setProperty("--pooka-room-width", roomWidth / 16 + "rem");
    root.style.setProperty("--pooka-room-row", roomRow / 16 + "rem");
    root.style.setProperty("--pooka-reading-width", readingFullWidth ? "100%" : readingWidth / 16 + "rem");
  }, [uiScale, uiFont, chatFont, chatSize, lineHeight, roomWidth, roomRow, readingWidth, readingFullWidth]);

  return <>{children}</>;
}
