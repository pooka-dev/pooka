"use client";

import { useEffect, type ReactNode } from "react";
import { NextIntlClientProvider, type AbstractIntlMessages } from "next-intl";
import en from "../../../messages/en.json";
import ko from "../../../messages/ko.json";
import { initializeWorkspaceView, useWorkspaceViewStore } from "@/stores/workspace-view-store";
import { localeCookie, readLocaleCookie, type Locale } from "@/lib/workspace-locale";
import { WorkspaceCopyProvider, workspaceText } from "@/lib/workspace-copy";

// Existing next-intl catalogs also contain arrays consumed through t.raw().
const messages = { en, ko } as unknown as Record<Locale, AbstractIntlMessages>;

export function WorkspaceLanguageProvider({ initialLocale, children }: {
  initialLocale: Locale;
  children: ReactNode;
}) {
  const ready = useWorkspaceViewStore((state) => state.ready);
  const preferred = useWorkspaceViewStore((state) => state.locale);
  const locale = ready ? preferred : initialLocale;
  useEffect(() => { void initializeWorkspaceView(initialLocale); }, [initialLocale]);
  useEffect(() => {
    document.documentElement.lang = locale;
    if (ready && readLocaleCookie() !== locale)
      document.cookie = `${localeCookie}=${locale}; Path=/; SameSite=Lax; Max-Age=31536000`;
  }, [locale, ready]);
  return (
    <WorkspaceCopyProvider value={locale}>
      <NextIntlClientProvider locale={locale} messages={messages[locale]}>
        <a href="#main" className="skip-link">{workspaceText(locale, "Skip to content")}</a>
        {children}
      </NextIntlClientProvider>
    </WorkspaceCopyProvider>
  );
}
