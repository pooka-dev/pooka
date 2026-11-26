import { getTranslations } from "next-intl/server";

import { SectionCard } from "@/components/settings/settings-section";
import { ThemeToggle } from "@/components/theme";

export default async function AppearanceSettingsPage() {
  const t = await getTranslations("appearance");
  return (
    <SectionCard title={t("scheme")} description={t("description")}>
      <ThemeToggle variant="options" />
    </SectionCard>
  );
}
