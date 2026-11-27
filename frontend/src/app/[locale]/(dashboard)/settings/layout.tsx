"use client";

import type { ReactNode } from "react";
import { useTranslations } from "next-intl";

import { SettingsNav } from "@/components/settings/settings-nav";

export default function SettingsLayout({ children }: { children: ReactNode }) {
  const t = useTranslations("nav");
  return (
    <div className="mx-auto w-full max-w-[48rem] space-y-4 pb-4">
      <h1 className="text-title text-balance">{t("settings")}</h1>
      <SettingsNav />
      <div className="min-w-0">{children}</div>
    </div>
  );
}
