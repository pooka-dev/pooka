"use client";

/**
 * Adapted from 8starlabs UI Status Monitor (MIT, see ./LICENSE): https://ui.8starlabs.com/docs/components/status-monitor
 * pooka changes: renders the schedule history from lib/schedule (one bar per run, oldest to
 * newest), 6px bars with 2px gaps, design-system tones, a spoken summary instead of 90 focusable
 * bars, and Korean labels. Each bar keeps a native title for pointer users.
 */
import { useWorkspaceText } from "@/lib/workspace-copy";
import { useEffect, useRef, useState } from "react";

import type { HistorySummary } from "@/lib/schedule/adapters";
import type { ScheduleTone } from "@/lib/schedule/status";
import { cn } from "@/lib/utils";

const BAR = 6;
const GAP = 2;
const SLOT_COUNTS = [90, 60, 30] as const;

const barTone: Record<ScheduleTone, string> = {
  success: "bg-status-success",
  warning: "bg-status-warning",
  danger: "bg-status-danger",
  neutral: "bg-muted-foreground/50",
};

function fit(width: number): number {
  return SLOT_COUNTS.find((slots) => width >= slots * (BAR + GAP) - GAP) ?? 30;
}

export type StatusMonitorProps = {
  history: HistorySummary;
  title: string;
  /** Formats a bar's time for its title, e.g. in the rule's time zone. */
  formatTime?: (iso: string) => string;
  className?: string;
};

export default function StatusMonitor({
  history,
  title,
  formatTime,
  className,
}: StatusMonitorProps) {
  const ui = useWorkspaceText();
  const ref = useRef<HTMLDivElement>(null);
  const [slots, setSlots] = useState<number>(30);

  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    const update = () => setSlots(fit(node.getBoundingClientRect().width));
    update();
    const observer = new ResizeObserver(update);
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  const bars = history.bars.slice(-slots);
  const ran = history.success + history.attention + history.neutral;
  const spoken =
    ran === 0
      ? ui("{0}: 아직 끝난 회차가 없습니다.", [title])
      : ui("{0}: 최근 {1}회 중 확인 필요 {2}회, 성공 {3}회, 변경 없음 등 {4}회.", [title, ran, history.attention, history.success, history.neutral]);

  return (
    <div ref={ref} className={cn("w-full min-w-0", className)}>
      <div className="flex flex-col gap-2" style={{ maxWidth: slots * (BAR + GAP) - GAP }}>
        <div className="flex items-baseline justify-between gap-2 text-sm leading-5">
          <span className="font-medium">{title}</span>
          <span className="text-muted-foreground text-xs leading-4 tabular-nums">
            {history.rate === null ? ui("기록 없음") : ui("확인 필요 없이 끝남 {0}%", [history.rate])}
          </span>
        </div>
        <p className="sr-only">{spoken}</p>
        <ol aria-hidden className="flex h-6 gap-0.5">
          {bars.map((bar, index) => (
            <li
              key={bar.key}
              title={
                bar.status
                  ? [
                      bar.at && formatTime ? formatTime(bar.at) : bar.at,
                      bar.status.label,
                      bar.summary,
                    ]
                      .filter(Boolean)
                      .join(" · ")
                  : ui("기록 없음")
              }
              className={cn(
                "h-full w-1.5 shrink-0",
                index === 0 && "rounded-l-[2px]",
                index === bars.length - 1 && "rounded-r-[2px]",
                bar.status ? barTone[bar.status.tone] : "bg-muted",
              )}
            />
          ))}
        </ol>
        <div className="text-muted-foreground flex justify-between text-xs leading-4">
          <span>{slots}{ui("회 전")}</span>
          <span>{ui("최근")}</span>
        </div>
      </div>
    </div>
  );
}
