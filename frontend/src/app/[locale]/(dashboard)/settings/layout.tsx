import type { ReactNode } from "react";
import { getTranslations } from "next-intl/server";

import { SettingsNav } from "@/components/settings/settings-nav";

export default async function SettingsLayout({ children }: { children: ReactNode }) {
  const t = await getTranslations("nav");
  return (
    <div className="mx-auto w-full max-w-[48rem] space-y-4 pb-4">
      <h1 className="text-title text-balance">{t("settings")}</h1>
      <SettingsNav />
      <div className="min-w-0">{children}</div>
    </div>
  );
}
