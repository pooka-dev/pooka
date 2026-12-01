"use client";

import { useTranslations } from "next-intl";

import { Button, Label } from "@/components/ui";

export type GalleryLocale = "ko" | "en";
export type GalleryTheme = "light" | "dark";
const widths = ["auto", "720", "320"] as const;
export type PreviewWidth = (typeof widths)[number];

interface GalleryToolbarProps {
  locale: GalleryLocale;
  theme: GalleryTheme;
  /** Null hides the width control for stories that size their own frame. */
  width: PreviewWidth | null;
  onLocaleChange: (value: GalleryLocale) => void;
  onThemeChange: (value: GalleryTheme) => void;
  onWidthChange: (value: PreviewWidth) => void;
}

export function GalleryToolbar({
  locale,
  theme,
  width,
  onLocaleChange,
  onThemeChange,
  onWidthChange,
}: GalleryToolbarProps) {
  const t = useTranslations("gallery");
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-x-4 gap-y-2">
      <fieldset className="ds-segment min-w-0">
        <legend className="sr-only">{t("theme")}</legend>
        {(["light", "dark"] as const).map((value) => (
          <Button
            key={value}
            type="button"
            size="sm"
            variant="ghost"
            aria-pressed={theme === value}
            onClick={() => onThemeChange(value)}
            className="ds-segment-item"
          >
            {t(value)}
          </Button>
        ))}
      </fieldset>
      {width !== null && <Label className="flex min-w-0 flex-wrap items-center gap-2">
        {t("width")}
        <select
          className="ds-control ds-control-text bg-card min-h-8 rounded-md border px-2"
          value={width}
          onChange={(event) => onWidthChange(event.target.value as PreviewWidth)}
        >
          {widths.map((value) => (
            <option key={value} value={value}>
              {value === "auto" ? t("auto") : `${value} px`}
            </option>
          ))}
        </select>
      </Label>}
      <Label className="flex min-w-0 items-center gap-2">
        <span className="sr-only">{t("language")}</span>
        <select
          className="ds-control ds-control-text bg-card min-h-8 rounded-md border px-2"
          value={locale}
          onChange={(event) => onLocaleChange(event.target.value as GalleryLocale)}
        >
          <option value="ko" lang="ko">
            한국어
          </option>
          <option value="en" lang="en">
            English
          </option>
        </select>
      </Label>
    </div>
  );
}
