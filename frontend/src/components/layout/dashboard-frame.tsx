"use client";

import { useEffect, useState, type ReactNode } from "react";
import { useActiveRoute } from "@/lib/active-route";
import { ROUTES } from "@/lib/constants";
import { SettingsOverlay } from "@/components/settings/settings-overlay";
import { UsageScopeNotice } from "@/components/settings/usage-scope-notice";
import { UsagePageViews } from "@/components/settings/usage-statistics";
import { cn } from "@/lib/utils";
import { Header } from "./header";
import { MobileTabBar } from "./mobile-tab-bar";
import { PageTransition } from "./page-transition";
import { Sidebar } from "./sidebar";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { useWorkspaceGrid, WorkspaceGridHost, WorkspaceLayoutProvider, WorkspacePanesProvider, type PaneMove } from "./workspace-grid";
import { WORKSPACE_CHAT_PAGE_MIN, WORKSPACE_MAIN_MIN } from "./workspace-panes";
import styles from "./workspace-grid.module.css";

export function DashboardFrame({ children, commands }: { children: ReactNode; commands?: ReactNode }) {
  const isActive = useActiveRoute();
  const chat = isActive(ROUTES.CHAT);
  // The settings routes take the whole window, like the settings layer over other screens.
  const settings = isActive(ROUTES.SETTINGS);
  const bare = chat || settings;
  const [nativeTitlebar, setNativeTitlebar] = useState(false);
  const [frame, setFrame] = useState<HTMLDivElement | null>(null);
  const [slot, setSlot] = useState<HTMLDivElement | null>(null);
  const { host, layout, panes } = useWorkspaceGrid(frame, slot, styles.tools ?? "",
    chat ? WORKSPACE_CHAT_PAGE_MIN : WORKSPACE_MAIN_MIN);
  useEffect(() => {
    setNativeTitlebar((window as Window & {
      agentKitDesktop?: { nativeTitlebar?: boolean };
    }).agentKitDesktop?.nativeTitlebar === true);
  }, []);
  return (
    <div data-app-frame data-native-titlebar={nativeTitlebar || undefined}
      className="text-body flex h-dvh min-h-0 min-w-0 flex-col overflow-clip">
      <UsagePageViews />
      <UsageScopeNotice />
      <WorkspaceGridHost.Provider value={host}>
        <WorkspaceLayoutProvider value={layout}>
          <WorkspacePanesProvider value={panes}>
            {nativeTitlebar && !bare && <div aria-hidden="true" className="native-window-strip" />}
            {!bare && <Sidebar><Header /></Sidebar>}
            <div ref={setFrame} data-workspace-grid-frame data-tools-stacked={layout.arrangement !== "side" || undefined}
              className={`${styles.grid} min-h-0 min-w-0 flex-1`}>
              <main id="main" tabIndex={-1} className={cn(
                "flex min-h-0 min-w-0 flex-1 flex-col",
                bare ? "overflow-clip" : "overflow-auto overscroll-contain px-3 py-4 sm:px-6 sm:pt-8 lg:pb-8",
              )}>
                <PageTransition>{children}</PageTransition>
              </main>
              <div ref={setSlot} className={styles.slot} />
            </div>
            {commands}
            {!bare && <MobileTabBar />}
            <PaneMoveAnnouncer move={panes.announcement} />
            {!settings && <SettingsOverlay />}
          </WorkspacePanesProvider>
        </WorkspaceLayoutProvider>
      </WorkspaceGridHost.Provider>
    </div>
  );
}

function PaneMoveAnnouncer({ move }: { move: PaneMove | null }) {
  const ui = useWorkspaceText();
  return (
    <p role="status" aria-live="polite" className="sr-only">
      {move && <span key={move.key}>{ui("{0} 패널을 {1}/{2}번째로 옮겼습니다", [move.title, move.position, move.total])}</span>}
    </p>
  );
}
