"use client";

import { useId, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";

import { SettingsView } from "@/components/settings/settings-view";
import { stripLocale } from "@/lib/active-route";
import { ROUTES } from "@/lib/constants";
import { DEFAULT_SETTINGS_SECTION, SETTINGS_ROUTES, settingsSectionForPath } from "@/lib/settings-sections";

/** The `/settings/*` routes show the same full-window settings as the layer over the chat. */
export default function SettingsLayout({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const titleId = useId();
  const section = settingsSectionForPath(stripLocale(pathname)) ?? DEFAULT_SETTINGS_SECTION;
  return (
    <SettingsView section={section} titleId={titleId}
      onSelect={(next) => router.push(SETTINGS_ROUTES[next])}
      onClose={() => (window.history.length > 1 ? router.back() : router.push(ROUTES.CHAT))}>
      {children}
    </SettingsView>
  );
}
