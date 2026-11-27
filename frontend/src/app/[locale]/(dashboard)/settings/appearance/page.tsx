import { getTranslations } from "next-intl/server";

import { SectionCard } from "@/components/settings/settings-section";
import { WorkspaceLayoutControls } from "@/components/settings/workspace-layout";
import { ThemeToggle } from "@/components/theme";

export default async function AppearanceSettingsPage() {
  const t = await getTranslations("appearance");
  return (
    <div className="grid gap-4">
      <SectionCard title={t("scheme")} description={t("description")}>
        <ThemeToggle variant="options" />
      </SectionCard>
      <SectionCard title={t("workspaceLayout.title")}>
        <WorkspaceLayoutControls />
      </SectionCard>
    </div>
  );
}
