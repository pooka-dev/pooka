"use client";

import type { SettingsSection } from "@/lib/settings-sections";
import { AppSettings, RunnerSettings } from "@/components/workbench/runtime-panel";
import { AccountSettings } from "./account-settings";
import { AppearanceSettings } from "./appearance-settings";
import { BrowserSettings } from "./browser-settings";
import { DocumentToolSettings } from "./document-tool-settings";
import { ExtensionsSettings } from "./extensions-settings";
import { MaskingPlayground } from "./masking-playground";
import { NotificationSettings } from "./notification-settings";
import { ProfileSettings } from "./profile-settings";
import { SlashCommandsSettings } from "./slash-commands-settings";

/** The content of one settings section, shared by the settings layer and the settings routes. */
export function SettingsSectionBody({ section }: { section: SettingsSection }) {
  switch (section) {
    case "runners": return <RunnerSettings />;
    case "extensions": return <ExtensionsSettings />;
    case "browser": return <BrowserSettings />;
    case "documents": return <DocumentToolSettings />;
    case "masking": return <MaskingPlayground />;
    case "appearance": return <AppearanceSettings />;
    case "app": return <AppSettings />;
    case "profile": return <ProfileSettings />;
    case "account": return <AccountSettings />;
    case "slash-commands": return <SlashCommandsSettings />;
    case "notifications": return <NotificationSettings />;
  }
}
