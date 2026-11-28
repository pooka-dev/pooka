"use client";

import { Check, CircleAlert, Clock3 } from "lucide-react";
import { useTranslations } from "next-intl";

import { cn } from "@/lib/utils";

import { TokenTable } from "./token-table";

const palette = [
  {
    label: "surface",
    token: "background / foreground",
    className: "bg-background text-foreground",
  },
  { label: "card", token: "card / card-foreground", className: "bg-card text-card-foreground" },
  {
    label: "primary",
    token: "primary / primary-foreground",
    className: "bg-primary text-primary-foreground",
  },
  {
    label: "muted",
    token: "muted / muted-foreground",
    className: "bg-muted text-muted-foreground",
  },
  { label: "ring", token: "ring", className: "border-2 border-ring bg-card text-foreground" },
  { label: "input", token: "input", className: "border-input bg-card text-foreground" },
] as const;

const spacing = [
  { label: "linked", value: 4 },
  { label: "related", value: 8 },
  { label: "inset", value: 12 },
  { label: "section", value: 16 },
  { label: "majorSection", value: 24 },
] as const;

const typography = [
  { role: "title", size: 18, line: 28, className: "ds-title", tight: true },
  { role: "heading", size: 16, line: 24, className: "ds-heading", tight: true },
  { role: "body", size: 14, line: 20, className: "ds-body", tight: false },
  { role: "control", size: 14, line: 20, className: "ds-control-text font-medium", tight: false },
  { role: "id", size: 12, line: 16, className: "ds-code", tight: false },
  { role: "meta", size: 12, line: 16, className: "ds-meta", tight: false },
] as const;

export function FoundationStory() {
  const t = useTranslations("gallery");
  const samples = {
    title: t("typeTitle"),
    heading: t("typeHeading"),
    body: t("typeBody"),
    control: t("typeControl"),
    id: "Sheet1!B4",
    meta: t("typeMeta"),
  };

  return (
    <div className="space-y-6">
      <section className="space-y-3">
        <h3 className="ds-heading">{t("tokenTable")}</h3>
        <p className="ds-meta">{t("tokenTableHint")}</p>
        <TokenTable />
      </section>
      <section className="space-y-3">
        <h3 className="ds-heading">{t("palette")}</h3>
        <div className="grid gap-2 @sm:grid-cols-2 @2xl:grid-cols-3">
          {palette.map(({ label, token, className }) => (
            <div
              key={label}
              className={cn(className, "flex min-w-0 flex-col gap-1 rounded-lg border p-3")}
            >
              <span className="ds-body font-medium">{t(label)}</span>
              <code className="ds-code [overflow-wrap:anywhere]">{token}</code>
            </div>
          ))}
        </div>
        <ul className="flex flex-wrap gap-2">
          <li className="ds-status-chip ds-status-success">
            <Check size={14} aria-hidden />
            {t("success")}
          </li>
          <li className="ds-status-chip ds-status-warning">
            <Clock3 size={14} aria-hidden />
            {t("warning")}
          </li>
          <li className="ds-status-chip ds-status-danger">
            <CircleAlert size={14} aria-hidden />
            {t("danger")}
          </li>
        </ul>
      </section>
      <section className="border-border min-w-0 space-y-3 border-t pt-5">
        <h3 className="ds-heading">{t("type")}</h3>
        <dl className="grid gap-x-6 gap-y-3 @xl:grid-cols-2">
          {typography.map(({ role, size, line, className, tight }) => (
            <div key={role} className="border-border min-w-0 space-y-1 border-b pb-3">
              <dt className="ds-meta flex flex-wrap items-baseline justify-between gap-x-2">
                <span className="font-medium">{t(`${role}Role`)}</span>
                <span className="font-mono tabular-nums">
                  {size}px / {line}px · {tight ? "-0.02em" : "0em"}
                </span>
              </dt>
              <dd className={className}>{samples[role]}</dd>
              <dd className="ds-meta">{t(`${role}Usage`)}</dd>
            </div>
          ))}
        </dl>
      </section>
      <section className="space-y-3">
        <h3 className="ds-heading">{t("spacing")}</h3>
        <dl className="grid gap-x-6 gap-y-2 @xl:grid-cols-2">
          {spacing.map(({ label, value }) => (
            <div
              key={value}
              className="ds-control-text grid grid-cols-[3rem_minmax(0,1fr)] items-center gap-2"
            >
              <dt className="ds-code tabular-nums">{value} px</dt>
              <dd className="flex min-w-0 items-center gap-2">
                <span
                  className="bg-primary h-2 shrink-0 rounded-full"
                  style={{ width: `${value}px` }}
                  aria-hidden
                />
                {t(label)}
              </dd>
            </div>
          ))}
        </dl>
      </section>
    </div>
  );
}
