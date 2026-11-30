"use client";

import { useEffect, useState, type ReactNode } from "react";
import { useActiveRoute } from "@/lib/active-route";
import { ROUTES } from "@/lib/constants";
import { cn } from "@/lib/utils";
import { Header } from "./header";
import { MobileTabBar } from "./mobile-tab-bar";
import { PageTransition } from "./page-transition";
import { Sidebar } from "./sidebar";

export function DashboardFrame({ children }: { children: ReactNode }) {
  const chat = useActiveRoute()(ROUTES.CHAT);
  const [nativeTitlebar, setNativeTitlebar] = useState(false);
  useEffect(() => {
    setNativeTitlebar((window as Window & {
      agentKitDesktop?: { nativeTitlebar?: boolean };
    }).agentKitDesktop?.nativeTitlebar === true);
  }, []);
  return (
    <div data-app-frame data-native-titlebar={nativeTitlebar || undefined}
      className="flex h-dvh min-h-0 min-w-0 flex-col overflow-clip">
      {nativeTitlebar && !chat && <div aria-hidden="true" className="native-window-strip" />}
      {!chat && <Sidebar><Header /></Sidebar>}
      <main
        id="main"
        tabIndex={-1}
        className={cn(
          "flex min-h-0 min-w-0 flex-1 flex-col",
          chat ? "overflow-clip" : "overflow-auto overscroll-contain px-3 py-4 sm:px-6 sm:pt-8 lg:pb-8",
        )}
      >
        <PageTransition>{children}</PageTransition>
      </main>
      {!chat && <MobileTabBar />}
    </div>
  );
}
