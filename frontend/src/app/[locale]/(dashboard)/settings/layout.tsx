"use client";

import { useEffect, useId, useRef, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";

import { SettingsView } from "@/components/settings/settings-view";
import { stripLocale } from "@/lib/active-route";
import { ROUTES } from "@/lib/constants";
import { DEFAULT_SETTINGS_SECTION, SETTINGS_ROUTES, settingsSectionForPath } from "@/lib/settings-sections";
import { useSettingsViewStore } from "@/stores/settings-view-store";

/** The `/settings/*` routes show the same full-window settings as the layer over the chat. */
export default function SettingsLayout({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const titleId = useId();
  const root = useRef<HTMLDivElement>(null);
  const section = settingsSectionForPath(stripLocale(pathname)) ?? DEFAULT_SETTINGS_SECTION;

  // Stay in the app: return to the last screen outside settings, otherwise the chat.
  const close = () => router.push(useSettingsViewStore.getState().returnTo ?? ROUTES.CHAT);
  const closeRef = useRef(close);
  closeRef.current = close;

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      // Menus and dialogs portaled out of the view handle their own Escape.
      if (event.key !== "Escape" || event.defaultPrevented) return;
      const target = event.target;
      if (target !== document.body && !(target instanceof Node && root.current?.contains(target))) return;
      event.preventDefault();
      closeRef.current();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, []);

  return (
    <div ref={root} className="flex min-h-0 min-w-0 flex-1 flex-col">
      <SettingsView section={section} titleId={titleId}
        onSelect={(next) => router.push(SETTINGS_ROUTES[next])}
        onClose={close}>
        {children}
      </SettingsView>
    </div>
  );
}
