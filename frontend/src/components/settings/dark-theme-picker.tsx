"use client";

import { useId } from "react";
import { useTranslations } from "next-intl";
import { darkThemeColors, darkThemes, type DarkThemeId } from "@/components/theme/dark-themes";
import { selectClass } from "@/components/workbench/shared";
import { useWorkspaceViewStore } from "@/stores/workspace-view-store";

export function DarkThemePicker() {
  const t = useTranslations("appearance.darkTheme");
  const id = useId();
  const theme = useWorkspaceViewStore((state) => state.darkTheme);
  const setView = useWorkspaceViewStore((state) => state.setView);
  const ready = useWorkspaceViewStore((state) => state.ready);
  const colors = darkThemeColors(theme);

  return (
    <div className="grid min-w-0 gap-1">
      <label htmlFor={id} className="text-body font-medium">
        {t("label")}
      </label>
      <div className="grid min-w-0 grid-cols-[minmax(0,1fr)_auto] items-center gap-2">
        <select
          id={id}
          aria-describedby={id + "-description"}
          className={selectClass + " pointer-coarse:min-h-11"}
          disabled={!ready}
          value={theme}
          onChange={(event) => setView({ darkTheme: event.currentTarget.value as DarkThemeId })}
        >
          <option value="default">{t("default")}</option>
          {Object.entries(darkThemes).map(([value, palette]) => (
            <option key={value} value={value}>
              {palette.name}
            </option>
          ))}
        </select>
        <span
          aria-hidden="true"
          className="flex h-full items-center gap-1.5 rounded-md border px-2"
          style={{
            backgroundColor: colors?.background ?? "oklch(8% 0.005 90)",
            color: colors?.foreground ?? "oklch(95% 0.005 90)",
          }}
        >
          <span
            className="size-3 rounded-sm border"
            style={{
              backgroundColor: colors?.surface ?? "oklch(23% 0.005 90)",
              borderColor: colors?.input ?? "#8c8886",
            }}
          />
          <span className="font-mono text-meta font-semibold">Aa</span>
          <span
            className="size-2.5 rounded-sm"
            style={{ backgroundColor: colors?.accent ?? "#ededed" }}
          />
        </span>
      </div>
      <p id={id + "-description"} className="text-meta text-muted-foreground">
        {t("description")}
      </p>
    </div>
  );
}
