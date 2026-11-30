"use client";

import { useEffect, useId, useState } from "react";
import { useTranslations } from "next-intl";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { selectClass } from "@/components/workbench/shared";
import { isWorkspaceFont } from "@/stores/workspace-view-store";

const presets = ["app", "systemSans", "systemSerif"] as const;
const fontSamples = ["Hamburgefonts 069 @Wmi", "한글 문서 글꼴", "字体 文檔 日本語"];

function usesLocalFont(family: string) {
  const context = document.createElement("canvas").getContext("2d");
  if (!context) return false;
  const measure = (stack: string) => {
    context.font = `48px ${stack}`;
    return fontSamples.map((sample) => context.measureText(sample).width);
  };
  // An absent family produces the fallback's metrics for every stack.
  return ["monospace", "serif", "sans-serif"].some((fallback) => {
    const defaultWidths = measure(fallback);
    return measure(`${JSON.stringify(family)}, ${fallback}`).some((width, i) => width !== defaultWidths[i]);
  });
}

export function AppearanceFont({
  label, value, onChange, disabled,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  disabled: boolean;
}) {
  const t = useTranslations("appearance.chat");
  const id = useId();
  const preset = presets.find((candidate) => candidate === value);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [missing, setMissing] = useState(false);
  useEffect(() => {
    setEditing(false);
    setMissing(!preset && !usesLocalFont(value));
  }, [preset, value]);
  const custom = editing || !preset;
  const family = editing ? draft : preset ? "" : value;

  return (
    <div role="group" aria-label={label} className="grid min-w-0 gap-2">
      <label htmlFor={id} className="text-body font-medium">{label}</label>
      <select
        id={id}
        className={selectClass}
        disabled={disabled}
        value={custom ? "custom" : preset}
        onChange={(event) => {
          setMissing(false);
          if (event.target.value === "custom") {
            setDraft(preset ? "" : value);
            setEditing(true);
          } else {
            setEditing(false);
            onChange(event.target.value);
          }
        }}
      >
        {presets.map((name) => <option key={name} value={name}>{t(name)}</option>)}
        <option value="custom">{t("customFont")}</option>
      </select>
      {custom && (
        <div className="flex min-w-0 flex-wrap items-end gap-2">
          <label htmlFor={id + "-family"} className="text-meta min-w-0 flex-[1_1_10rem]">
            {t("localFont")}
            <Input
              id={id + "-family"}
              value={family}
              className="mt-1"
              maxLength={80}
              disabled={disabled}
              aria-invalid={missing || undefined}
              aria-describedby={missing ? id + "-error" : undefined}
              onChange={(event) => {
                setMissing(false);
                setEditing(true);
                setDraft(event.target.value);
              }}
            />
          </label>
          <Button type="button" variant="outline" disabled={disabled || !isWorkspaceFont(family.trim())}
            onClick={() => {
              const next = family.trim();
              if (!usesLocalFont(next)) {
                setMissing(true);
                return;
              }
              setMissing(false);
              onChange(next);
              setEditing(false);
            }}>
            {t("applyFont")}
          </Button>
          {missing && <p id={id + "-error"} role="alert" className="text-meta text-status-danger basis-full">
            {t(editing ? "fontUnavailable" : "fontFallback")}
          </p>}
        </div>
      )}
    </div>
  );
}
