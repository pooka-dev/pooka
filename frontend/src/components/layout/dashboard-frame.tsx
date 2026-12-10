"use client";

import { useEffect, useState, type ReactNode } from "react";
import { useActiveRoute } from "@/lib/active-route";
import { ROUTES } from "@/lib/constants";
import { SettingsOverlay } from "@/components/settings/settings-overlay";
import { UsagePageViews } from "@/components/settings/usage-statistics";
import { cn } from "@/lib/utils";
import { Header } from "./header";
import { MobileTabBar } from "./mobile-tab-bar";
import { PageTransition } from "./page-transition";
import { Sidebar } from "./sidebar";
import { useWorkspaceGrid, WorkspaceGridHost, WorkspaceLayoutProvider } from "./workspace-grid";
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
  const { host, layout } = useWorkspaceGrid(frame, slot, styles.tools ?? "");
  useEffect(() => {
    setNativeTitlebar((window as Window & {
      agentKitDesktop?: { nativeTitlebar?: boolean };
    }).agentKitDesktop?.nativeTitlebar === true);
  }, []);
  return (
    <div data-app-frame data-native-titlebar={nativeTitlebar || undefined}
      className="text-body flex h-dvh min-h-0 min-w-0 flex-col overflow-clip">
      <UsagePageViews />
      <WorkspaceGridHost.Provider value={host}>
        <WorkspaceLayoutProvider value={layout}>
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
          {!settings && <SettingsOverlay />}
        </WorkspaceLayoutProvider>
      </WorkspaceGridHost.Provider>
    </div>
  );
}
