"use client";

import { useTranslations } from "next-intl";
import { useRef } from "react";
import { ThemeToggle } from "@/components/theme";
import { darkThemeColors } from "@/components/theme/dark-themes";
import { useColorScheme } from "@/components/theme/use-color-scheme";
import { isLocale } from "@/lib/workspace-locale";
import { selectClass } from "@/components/workbench/shared";
import { Button } from "@/components/ui/button";
import {
  workspaceViewDefaults as defaults,
  workspaceViewRanges as ranges,
  initializeWorkspaceView,
  useWorkspaceViewStore,
} from "@/stores/workspace-view-store";
import { AppearanceFont } from "./appearance-font";
import { AppearanceRange } from "./appearance-range";
import { DarkThemePicker } from "./dark-theme-picker";
import { SectionCard } from "./settings-section";

const interfaceDefaults = {
  theme: defaults.theme,
  darkTheme: defaults.darkTheme,
  accent: defaults.accent,
  uiScale: defaults.uiScale,
  paneOrder: defaults.paneOrder,
  paneWidths: defaults.paneWidths,
};
const textDefaults = {
  uiFont: defaults.uiFont,
  baseSize: defaults.baseSize,
  chatLineHeight: defaults.chatLineHeight,
  readingWidth: defaults.readingWidth,
  readingFullWidth: defaults.readingFullWidth,
};
const textPresets = {
  compact: 12,
  standard: 13,
  comfortable: 14,
} as const;
const listDefaults = {
  roomWidth: defaults.roomWidth,
  density: defaults.density,
  previewWidth: defaults.previewWidth,
  filesWidth: defaults.filesWidth,
};

export function AppearanceSettings() {
  const t = useTranslations("appearance");
  const view = useWorkspaceViewStore();
  const { ready, setView } = view;
  const accentInput = useRef<HTMLInputElement>(null);
  const mode = useColorScheme(view.theme);
  const themeAccent = mode === "dark" ? darkThemeColors(view.darkTheme)?.accent ?? "#ededed" : "#0d0d0d";
  const reset = (values: Parameters<typeof setView>[0], label: string) => (
    <Button
      type="button"
      size="compact"
      variant="ghost"
      className="pointer-coarse:min-h-11"
      disabled={
        !ready ||
        Object.entries(values).every(([key, value]) =>
          JSON.stringify(view[key as keyof typeof values]) === JSON.stringify(value))
      }
      onClick={() => setView(values)}
    >
      {label}
    </Button>
  );

  return (
    <div className="grid min-w-0 gap-4">
      <p className="text-meta text-muted-foreground">{t("appliesLocally")}</p>
      {(view.loadError || view.error) && (
        <div className="text-body rounded-card border-status-danger/30 bg-status-danger/10 flex flex-wrap items-center justify-between gap-2 border p-3">
          <p role="status" className="text-status-danger">
            {t(view.loadError ? "loadError" : "saveError")}
          </p>
          <Button type="button" variant="outline" size="compact"
            onClick={view.loadError ? () => void initializeWorkspaceView() : view.retrySave}>
            {t(view.loadError ? "retryLoad" : "retrySave")}
          </Button>
        </div>
      )}
      <SectionCard
        title={t("interface.title")}
        action={reset(interfaceDefaults, t("interface.reset"))}
      >
        <div className="grid gap-3">
          <label className="text-body grid min-w-0 gap-1 font-medium">
            {t("interface.language")}
            <select className={selectClass} value={view.locale} disabled={!ready}
              onChange={(event) => {
                const locale = event.currentTarget.value;
                if (isLocale(locale)) setView({ locale });
              }}>
              <option lang="en" value="en">English</option>
              <option lang="ko" value="ko">한국어</option>
            </select>
          </label>
          <div>
            <p className="text-body mb-1.5 font-medium">{t("scheme")}</p>
            <ThemeToggle variant="options" />
          </div>
          <DarkThemePicker />
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label className="text-body flex flex-wrap items-center gap-3 font-medium">
              {t("interface.accent")}
              <input ref={accentInput} type="color" className="focus-visible:outline-ring size-9 rounded-sm focus-visible:outline-2"
                value={view.accent === "default" ? themeAccent : view.accent}
                disabled={!ready} onChange={(event) => setView({ accent: event.currentTarget.value })} />
            </label>
            {view.accent !== "default" && (
              <Button type="button" size="compact" variant="outline" disabled={!ready}
                onClick={() => {
                  setView({ accent: "default" });
                  accentInput.current?.focus();
                }}>
                {t("interface.resetAccent")}
              </Button>
            )}
          </div>
          <AppearanceRange label={t("interface.scale")} {...ranges.uiScale} value={view.uiScale}
            unit="%" onChange={(uiScale) => setView({ uiScale })} disabled={!ready} />
        </div>
      </SectionCard>
      <SectionCard
        title={t("chat.title")}
        description={t("chat.description")}
        action={reset(textDefaults, t("chat.reset"))}
      >
        <div className="grid gap-3">
          <AppearanceFont label={t("chat.font")} value={view.uiFont}
            onChange={(uiFont) => setView({ uiFont })} disabled={!ready} />
          <div className="grid gap-1.5">
            <p className="text-body font-medium">{t("chat.presets")}</p>
            <div role="group" aria-label={t("chat.presets")} className="flex flex-wrap gap-2">
              {(Object.keys(textPresets) as (keyof typeof textPresets)[]).map((preset) => {
                const size = textPresets[preset];
                const active = view.baseSize === size;
                return (
                  <Button key={preset} type="button" size="compact" variant={active ? "secondary" : "outline"}
                    className="pointer-coarse:min-h-11" aria-pressed={active} disabled={!ready}
                    onClick={() => setView({ baseSize: size })}>
                    {t(`chat.${preset}`)}
                  </Button>
                );
              })}
            </div>
          </div>
          <AppearanceRange label={t("chat.baseSize")} {...ranges.baseSize} value={view.baseSize}
            unit=" px" onChange={(baseSize) => setView({ baseSize })} disabled={!ready} />
          <AppearanceRange label={t("chat.lineHeight")} {...ranges.chatLineHeight} value={view.chatLineHeight}
            unit="%" onChange={(chatLineHeight) => setView({ chatLineHeight })} disabled={!ready} />
          <AppearanceRange label={t("workspaceLayout.reading")} {...ranges.readingWidth}
            value={view.readingWidth}
            unit=" px" onChange={(readingWidth) => setView({ readingWidth })} disabled={!ready || view.readingFullWidth} />
          <label className="text-body flex items-center gap-2">
            <input type="checkbox" checked={view.readingFullWidth} disabled={!ready}
              onChange={(event) => setView({ readingFullWidth: event.target.checked })} />
            {t("workspaceLayout.full")}
          </label>
          <div className="bg-muted rounded-card min-w-0 space-y-1.5 p-3">
            <p className="text-meta text-muted-foreground">{t("chat.preview")}</p>
            <p className="text-heading">{t("chat.previewHeading")}</p>
            <p className="text-chat-content wrap-anywhere">
              <span>{t("chat.previewSentence")}</span>
            </p>
            <p className="text-chat-content wrap-anywhere">
              <span lang="ko">11월_거래처-ACME_최종-v12.xlsx</span> ·{" "}
              <code className="font-mono">C14 = 12</code>
            </p>
            <p className="text-composer-content text-muted-foreground border-workspace-divider wrap-anywhere border-t pt-2">
              {t("chat.composerPreview")}
            </p>
          </div>
        </div>
      </SectionCard>
      <SectionCard
        title={t("workspaceLayout.title")}
        description={t("workspaceLayout.description")}
        action={reset(listDefaults, t("workspaceLayout.reset"))}
      >
        <div className="grid gap-3">
          <AppearanceRange label={t("workspaceLayout.width")} {...ranges.roomWidth} value={view.roomWidth}
            unit=" px" onChange={(roomWidth) => setView({ roomWidth })} disabled={!ready} />
          <AppearanceRange label={t("workspaceLayout.density")} {...ranges.density} value={view.density}
            unit=" px" onChange={(density) => setView({ density })} disabled={!ready} />
        </div>
      </SectionCard>
    </div>
  );
}
