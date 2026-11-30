"use client";

import { useEffect, useId, useState } from "react";
import { useTranslations } from "next-intl";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { selectClass } from "@/components/workbench/shared";
import { isWorkspaceFont } from "@/stores/workspace-view-store";

const presets = ["app", "systemSans", "systemSerif"] as const;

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
  useEffect(() => setEditing(false), [value]);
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
              onChange={(event) => {
                setEditing(true);
                setDraft(event.target.value);
              }}
            />
          </label>
          <Button type="button" variant="outline" disabled={disabled || !isWorkspaceFont(family.trim())}
            onClick={() => {
              onChange(family.trim());
              setEditing(false);
            }}>
            {t("applyFont")}
          </Button>
        </div>
      )}
    </div>
  );
}
