"use client";

// Layout follows the abui Timeline block (https://www.abui.io/blocks/timeline).
import { useWorkspaceText } from "@/lib/workspace-copy";
import { useEffect, useId, useRef } from "react";

import { Status, StatusIndicator, StatusLabel } from "@/components/kibo-ui/status";
import type { TimelineRow, TimelineSlot } from "@/lib/schedule/adapters";
import { cn } from "@/lib/utils";

const HOUR_EM = 8;
const LABEL_EM = 16;
const ROW_EM = 4;
/** Wide enough for "09:00 로그인 대기"; shrinks only when the next slot in the row is closer. */
const LABEL_SLOT_EM = 15.33;
const TIME_SLOT_EM = 6;

export type DayTimelineProps = {
  rows: TimelineRow[];
  label: string;
  startHour?: number;
  endHour?: number;
  /** Minute of the day for the now marker, in the rows' time zone; omit for other days. */
  nowMinutes?: number;
  selectedKey?: string;
  onSelectSlot?: (slot: TimelineSlot, row: TimelineRow) => void;
  className?: string;
};

function clock(minutes: number) {
  return `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
}

export function DayTimeline({
  rows,
  label,
  startHour = 6,
  endHour = 22,
  nowMinutes,
  selectedKey,
  onSelectSlot,
  className,
}: DayTimelineProps) {
  const ui = useWorkspaceText();
  const headingId = useId();
  const scroller = useRef<HTMLDivElement>(null);
  const hours = Array.from({ length: endHour - startHour }, (_, index) => startHour + index);
  const gridWidth = hours.length * HOUR_EM;
  const toX = (minutes: number) => ((minutes - startHour * 60) / 60) * HOUR_EM;
  const inRange = (minutes: number) => minutes >= startHour * 60 && minutes < endHour * 60;
  const showNow = nowMinutes !== undefined && inRange(nowMinutes);
  const firstSlot = Math.min(
    ...rows.flatMap((row) => row.slots.map((slot) => slot.startMinutes)).filter(inRange),
  );
  const focusMinutes = showNow ? nowMinutes : Number.isFinite(firstSlot) ? firstSlot : undefined;

  useEffect(() => {
    if (focusMinutes === undefined || !scroller.current) return;
    const emPx = parseFloat(getComputedStyle(scroller.current).fontSize) || 12;
    scroller.current.scrollLeft = Math.max(0, (toX(focusMinutes) - HOUR_EM * 2) * emPx);
    // toX depends only on startHour.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusMinutes, startHour]);

  const unit = (value: number) => `calc(${value} * var(--text-body))`;

  return (
    <section
      aria-labelledby={headingId}
      className={cn("bg-card text-body min-w-0 rounded-lg border", className)}
    >
      <h3 id={headingId} className="sr-only">
        {label}
      </h3>
      <div ref={scroller} role="region" aria-label={label} className="overflow-x-auto">
        <div className="relative" style={{ width: unit(LABEL_EM + gridWidth) }}>
          <div className="bg-muted/60 text-muted-foreground flex min-h-8 border-b text-meta">
            <div
              className="bg-muted sticky left-0 z-20 flex shrink-0 items-center border-r px-3 py-1"
              style={{ width: unit(LABEL_EM) }}
            >{ui("예약")}
            </div>
            {hours.map((hour) => (
              <div
                key={hour}
                className="border-border/60 flex shrink-0 items-center border-l px-2 py-1 whitespace-nowrap tabular-nums"
                style={{ width: unit(HOUR_EM) }}
              >
                {clock(hour * 60)}
              </div>
            ))}
          </div>

          <div className="relative">
          {rows.length === 0 ? (
            <p className="text-muted-foreground px-3 py-4 text-body">{ui("이날 예정된 회차가 없습니다.")}
            </p>
          ) : (
            <ul className="relative">
              {rows.map((row) => {
                const slots = row.slots.filter((slot) => inRange(slot.startMinutes));
                return (
                  <li
                    key={row.ruleId}
                    className="flex border-b last:border-b-0"
                    style={{ minHeight: unit(ROW_EM) }}
                  >
                    <div
                      className="bg-card sticky left-0 z-20 flex shrink-0 flex-col justify-center border-r px-3 py-1.5"
                      style={{ width: unit(LABEL_EM) }}
                    >
                      <span className="truncate text-body font-medium">{row.label}</span>
                      <span className="text-muted-foreground truncate text-meta">
                        {row.roomTitle} · {row.timeZone}
                      </span>
                    </div>
                    <div className="relative shrink-0" style={{ width: unit(gridWidth) }}>
                      {hours.map((hour) => (
                        <span
                          key={hour}
                          aria-hidden
                          className="border-border/60 absolute inset-y-0 border-l"
                          style={{ left: unit(toX(hour * 60)) }}
                        />
                      ))}
                      {slots.map((slot, index) => {
                        const next = slots[index + 1];
                        const room = next
                          ? toX(next.startMinutes) - toX(slot.startMinutes)
                          : Infinity;
                        const run = (slot.durationMinutes / 60) * HOUR_EM;
                        const width = Math.min(Math.max(LABEL_SLOT_EM, run), room) - 0.35;
                        const planned = slot.status.label === "예정";
                        return (
                          <button
                            key={slot.key}
                            type="button"
                            aria-pressed={selectedKey === slot.key}
                            aria-label={`${row.label}, ${clock(slot.startMinutes)}, ${slot.status.label}`}
                            onClick={() => onSelectSlot?.(slot, row)}
                            className={cn(
                              "bg-card absolute top-1/2 z-10 flex min-h-8 -translate-y-1/2 items-center rounded-md px-0.5 py-0.5 text-left",
                              "hover:shadow-[inset_0_0_0_999px_rgb(11_11_11/0.04)]",
                              planned && "border-border bg-card border border-dashed",
                              selectedKey === slot.key &&
                                "outline-foreground outline-2 outline-offset-1",
                            )}
                            style={{
                              left: unit(toX(slot.startMinutes) + 0.15),
                              width: unit(Math.max(TIME_SLOT_EM, width)),
                            }}
                          >
                            <Status tone={slot.status.tone} size="compact" className="w-full">
                              <StatusIndicator />
                              <StatusLabel className="tabular-nums">
                                {clock(slot.startMinutes)}
                                {width >= LABEL_SLOT_EM - 0.35 ? ` ${slot.status.label}` : ""}
                              </StatusLabel>
                            </Status>
                          </button>
                        );
                      })}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}

          {showNow ? (
            <div
              aria-hidden
              className="bg-foreground pointer-events-none absolute top-0 bottom-0 z-[5] w-0.5"
              style={{ left: `calc(${LABEL_EM + toX(nowMinutes)} * var(--text-body) - 1px)` }}
            >
              <span className="bg-foreground text-background absolute -top-px left-1 rounded-r-[4px] px-1 text-meta whitespace-nowrap tabular-nums">{ui("지금")} {clock(nowMinutes)}
              </span>
            </div>
          ) : null}
          </div>
        </div>
      </div>
    </section>
  );
}
