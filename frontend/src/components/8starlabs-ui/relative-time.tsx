"use client";

/**
 * Adapted from 8starlabs UI Relative Time (MIT, see ./LICENSE): https://ui.8starlabs.com/docs/components/relative-time
 * pooka changes: Radix tooltip, Korean default locale, the absolute time is shown in the rule's
 * time zone (not UTC), and `now` can be fixed for samples and tests.
 */
import { useWorkspaceText } from "@/lib/workspace-copy";
import type { ComponentPropsWithoutRef } from "react";

import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";

const UNITS: Array<{ unit: Intl.RelativeTimeFormatUnit; ms: number }> = [
  { unit: "year", ms: 365.25 * 86_400_000 },
  { unit: "month", ms: 30.44 * 86_400_000 },
  { unit: "week", ms: 7 * 86_400_000 },
  { unit: "day", ms: 86_400_000 },
  { unit: "hour", ms: 3_600_000 },
  { unit: "minute", ms: 60_000 },
  { unit: "second", ms: 1_000 },
];

export function formatRelative(date: Date, now: Date, locale: string): string {
  const difference = date.getTime() - now.getTime();
  const match = UNITS.find(({ ms }) => Math.abs(difference) >= ms);
  const format = new Intl.RelativeTimeFormat(locale, { numeric: "auto" });
  return match
    ? format.format(Math.round(difference / match.ms), match.unit)
    : format.format(0, "second");
}

export type RelativeTimeProps = Omit<ComponentPropsWithoutRef<"time">, "dateTime"> & {
  date: Date | string | number;
  /** IANA zone used for the absolute time in the tooltip. */
  timeZone?: string;
  locale?: string;
  now?: Date;
  showTooltip?: boolean;
};

export default function RelativeTime({
  date: input,
  timeZone,
  locale: requestedLocale,
  now = new Date(),
  showTooltip = true,
  className,
  children,
  ...props
}: RelativeTimeProps) {
  const ui = useWorkspaceText();
  const locale = requestedLocale ?? ui.locale;
  const date = input instanceof Date ? input : new Date(input);
  if (Number.isNaN(date.getTime())) {
    return <span className={cn("text-muted-foreground", className)}>{ui("시각 없음")}</span>;
  }

  const absolute = new Intl.DateTimeFormat(locale, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZone,
    timeZoneName: "short",
  }).format(date);
  const time = (
    <time
      dateTime={date.toISOString()}
      title={showTooltip ? undefined : absolute}
      className={cn("tabular-nums", className)}
      {...props}
    >
      {children ?? formatRelative(date, now, locale)}
    </time>
  );

  if (!showTooltip) return time;

  // The trigger is a button so keyboard users can reach the absolute time as well.
  return (
    <Tooltip>
      <TooltipTrigger
        type="button"
        aria-description={absolute}
        className="cursor-default rounded-sm underline decoration-dotted underline-offset-4"
      >
        {time}
      </TooltipTrigger>
      <TooltipContent side="top">{absolute}</TooltipContent>
    </Tooltip>
  );
}
