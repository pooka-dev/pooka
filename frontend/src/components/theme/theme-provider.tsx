"use client";

import { useEffect } from "react";
import { initializeWorkspaceView, useWorkspaceViewStore } from "@/stores/workspace-view-store";
import { applyWorkspaceColors } from "./dark-themes";
import { useColorScheme } from "./use-color-scheme";

function fontStack(value: string, fallback: string) {
  if (value === "app") return fallback;
  if (value === "systemSans") return "var(--pooka-system-sans)";
  if (value === "systemSerif") return 'ui-serif, Georgia, "AppleMyungjo", Batang, serif';
  return JSON.stringify(value) + ", " + fallback;
}

interface ThemeProviderProps {
  children: React.ReactNode;
}

export function ThemeProvider({ children }: ThemeProviderProps) {
  const theme = useWorkspaceViewStore((state) => state.theme);
  const colorScheme = useColorScheme(theme);
  const darkTheme = useWorkspaceViewStore((state) => state.darkTheme);
  const accent = useWorkspaceViewStore((state) => state.accent);
  const uiScale = useWorkspaceViewStore((state) => state.uiScale);
  const uiFont = useWorkspaceViewStore((state) => state.uiFont);
  const chatFont = useWorkspaceViewStore((state) => state.chatFont);
  const composerFont = useWorkspaceViewStore((state) => state.composerFont);
  const chatSize = useWorkspaceViewStore((state) => state.chatSize);
  const lineHeight = useWorkspaceViewStore((state) => state.chatLineHeight);
  const composerSize = useWorkspaceViewStore((state) => state.composerSize);
  const roomListSize = useWorkspaceViewStore((state) => state.roomListSize);
  const fileListSize = useWorkspaceViewStore((state) => state.fileListSize);
  const panelSize = useWorkspaceViewStore((state) => state.panelSize);
  const widgetSize = useWorkspaceViewStore((state) => state.widgetSize);
  const statusSize = useWorkspaceViewStore((state) => state.statusSize);
  const codeSize = useWorkspaceViewStore((state) => state.codeSize);
  const roomWidth = useWorkspaceViewStore((state) => state.roomWidth);
  const roomRow = useWorkspaceViewStore((state) => state.density);
  const readingWidth = useWorkspaceViewStore((state) => state.readingWidth);
  const readingFullWidth = useWorkspaceViewStore((state) => state.readingFullWidth);

  useEffect(() => {
    void initializeWorkspaceView();
  }, []);

  useEffect(() => {
    const root = document.documentElement;
    root.classList.remove("light", "dark");
    root.classList.add(colorScheme);
    root.style.colorScheme = colorScheme;
    applyWorkspaceColors(root.style, colorScheme === "dark" ? darkTheme : "default", accent);
  }, [colorScheme, darkTheme, accent]);

  useEffect(() => {
    const root = document.documentElement;
    root.style.setProperty("--pooka-ui-scale", uiScale + "%");
    root.style.setProperty("--pooka-body-font", fontStack(uiFont, "var(--font-body)"));
    root.style.setProperty("--pooka-chat-font", fontStack(chatFont, "var(--pooka-body-font)"));
    root.style.setProperty("--pooka-composer-font", fontStack(composerFont, "var(--font-body)"));
    root.style.setProperty("--pooka-chat-size", chatSize / 16 + "rem");
    root.style.setProperty("--pooka-chat-line-height", String(lineHeight / 100));
    for (const [area, size] of Object.entries({
      composer: composerSize, "room-list": roomListSize, "file-list": fileListSize,
      panel: panelSize, widget: widgetSize, status: statusSize, code: codeSize,
    })) root.style.setProperty(`--pooka-${area}-size`, size / 16 + "rem");
    root.style.setProperty("--pooka-room-width", roomWidth / 16 + "rem");
    root.style.setProperty("--pooka-room-row", roomRow / 16 + "rem");
    root.style.setProperty("--pooka-reading-width", readingFullWidth ? "100%" : readingWidth / 16 + "rem");
  }, [uiScale, uiFont, chatFont, composerFont, chatSize, lineHeight, composerSize, roomListSize, fileListSize,
    panelSize, widgetSize, statusSize, codeSize, roomWidth, roomRow, readingWidth, readingFullWidth]);

  return <>{children}</>;
}
