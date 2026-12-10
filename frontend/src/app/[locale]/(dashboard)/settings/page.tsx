import { redirect } from "next/navigation";

import { DEFAULT_SETTINGS_SECTION, SETTINGS_ROUTES } from "@/lib/settings-sections";

export default function SettingsIndex() {
  redirect(SETTINGS_ROUTES[DEFAULT_SETTINGS_SECTION]);
}
