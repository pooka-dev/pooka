"use client";

import { addDays } from "date-fns";
import { CircleAlert } from "lucide-react";
import { useMemo, useState } from "react";

import RelativeTime from "@/components/8starlabs-ui/relative-time";
import StatusMonitor from "@/components/8starlabs-ui/status-monitor";
import Timeline, {
  TimelineDescription,
  TimelineHeader,
  TimelineItem,
  TimelineMeta,
  TimelineTitle,
} from "@/components/8starlabs-ui/timeline";
import { Banner, BannerAction, BannerIcon, BannerTitle } from "@/components/kibo-ui/banner";
import { ImageZoom } from "@/components/kibo-ui/image-zoom";
import {
  MiniCalendar,
  MiniCalendarDay,
  MiniCalendarDays,
  MiniCalendarNavigation,
} from "@/components/kibo-ui/mini-calendar";
import { Status, StatusIndicator, StatusLabel } from "@/components/kibo-ui/status";
import { DayTimeline } from "@/components/schedule/day-timeline";
import { Button } from "@/components/ui";
import {
  countByDay,
  toDayTimeline,
  toHistoryBars,
  toStepItems,
  type TimelineRow,
  type TimelineSlot,
  zonedParts,
} from "@/lib/schedule/adapters";
import type { OccurrenceStatus } from "@/lib/schedule/contract";
import { cn } from "@/lib/utils";

import {
  ruleNames,
  SAMPLE_NOW,
  SAMPLE_TODAY,
  SAMPLE_WEEK_START,
  SAMPLE_ZONE,
  sampleDetails,
  sampleHistory,
  sampleOccurrences,
  sampleScreenshot,
} from "./fixtures";
import { scheduleStoryMessages } from "./messages";

type Copy = (typeof scheduleStoryMessages)["ko" | "en"];
type ActionKey = keyof Copy["actions"];

const dayKey = (date: Date) => zonedParts(date.toISOString(), SAMPLE_ZONE).date;

const ACTIONS: Partial<Record<OccurrenceStatus, { key: ActionKey; primary: boolean }[]>> = {
  WAITING_AUTH: [{ key: "resume", primary: true }],
  EXTERNAL_CONSENT_REQUIRED: [{ key: "consent", primary: true }],
  SCOPE_MISMATCH: [{ key: "fixScope", primary: false }],
  SKIPPED_MISSED: [
    { key: "runOnce", primary: true },
    { key: "skip", primary: false },
  ],
};

export function DayStory({ locale }: { locale: "ko" | "en" }) {
  const copy = scheduleStoryMessages[locale];
  const [day, setDay] = useState(SAMPLE_TODAY);
  const [selected, setSelected] = useState<{ slot: TimelineSlot; row: TimelineRow } | null>(null);
  const [notice, setNotice] = useState("");

  const counts = useMemo(() => countByDay(sampleOccurrences), []);
  const rows = useMemo(() => toDayTimeline(sampleOccurrences, day, ruleNames), [day]);
  const consentWaiting = rows.some((row) =>
    row.slots.some((slot) => slot.status.label === "전송 확인 필요"),
  );
  const fmt = useMemo(
    () =>
      new Intl.DateTimeFormat(locale, {
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        timeZone: SAMPLE_ZONE,
      }),
    [locale],
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="max-w-prose space-y-1">
          <h3 className="ds-heading">{copy.dayTitle}</h3>
          <p className="ds-meta">{copy.dayHint}</p>
        </div>
        <MiniCalendar
          aria-label={copy.dayTitle}
          defaultStartDate={SAMPLE_WEEK_START}
          today={SAMPLE_NOW}
          value={addDays(
            SAMPLE_WEEK_START,
            Math.round((Date.parse(day) - Date.parse("2026-11-24")) / 86_400_000),
          )}
          onValueChange={(date) => {
            if (!date) return;
            setDay(dayKey(date));
            setSelected(null);
            setNotice("");
          }}
        >
          <MiniCalendarNavigation direction="prev" />
          <MiniCalendarDays>
            {(date) => {
              const attention = counts[dayKey(date)]?.attention ?? 0;
              return (
                <MiniCalendarDay
                  key={date.toISOString()}
                  date={date}
                  note={
                    attention ? (
                      <span className="text-status-warning font-medium">
                        {copy.attention(attention)}
                      </span>
                    ) : (
                      <span aria-hidden className="text-transparent">
                        ·
                      </span>
                    )
                  }
                  noteLabel={attention ? copy.attentionSpoken(attention) : undefined}
                />
              );
            }}
          </MiniCalendarDays>
          <MiniCalendarNavigation direction="next" />
        </MiniCalendar>
      </div>

      {consentWaiting ? (
        <Banner tone="warning" inset>
          <BannerIcon icon={CircleAlert} tone="warning" />
          <BannerTitle>{copy.consentBanner}</BannerTitle>
          <BannerAction onClick={() => setNotice(copy.consentDone)}>
            {copy.consentAction}
          </BannerAction>
        </Banner>
      ) : null}

      <DayTimeline
        rows={rows}
        label={copy.dayLabel(day)}
        nowMinutes={
          day === SAMPLE_TODAY
            ? zonedParts(SAMPLE_NOW.toISOString(), SAMPLE_ZONE).minutes
            : undefined
        }
        selectedKey={selected?.slot.key}
        onSelectSlot={(slot, row) => {
          setSelected({ slot, row });
          setNotice("");
        }}
      />

      <p role="status" className="ds-body min-h-5">
        {notice}
      </p>

      {selected ? (
        <RunPanel
          copy={copy}
          slot={selected.slot}
          row={selected.row}
          fmt={fmt}
          onAction={setNotice}
        />
      ) : (
        <p className="ds-body text-muted-foreground">{copy.pickSlot}</p>
      )}
    </div>
  );
}

function RunPanel({
  copy,
  slot,
  row,
  fmt,
  onAction,
}: {
  copy: Copy;
  slot: TimelineSlot;
  row: TimelineRow;
  fmt: Intl.DateTimeFormat;
  onAction: (message: string) => void;
}) {
  const detail = slot.runId ? sampleDetails[slot.runId] : undefined;
  const steps = detail ? toStepItems(detail) : [];
  const code = sampleOccurrences.find(
    (item) => `${item.rule_id}:${item.occurrence}` === slot.key,
  )?.status;
  const actions = (code && ACTIONS[code]) ?? [];

  return (
    <section
      aria-label={`${row.label} ${fmt.format(new Date(slot.plannedAt))}`}
      className="ds-surface grid gap-4 @2xl:grid-cols-2"
    >
      <div className="min-w-0 space-y-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h4 className="ds-heading">{row.label}</h4>
            <Status tone={slot.status.tone}>
              <StatusIndicator />
              <StatusLabel>{slot.status.label}</StatusLabel>
            </Status>
          </div>
          <p className="ds-meta">
            {row.roomTitle} · {copy.plannedAt} {fmt.format(new Date(slot.plannedAt))} ·{" "}
            <RelativeTime
              date={slot.plannedAt}
              now={SAMPLE_NOW}
              timeZone={SAMPLE_ZONE}
              locale="ko"
            />
          </p>
        </div>
        {actions.length ? (
          <div className="flex flex-wrap gap-2">
            {actions.map(({ key, primary }) => (
              <Button
                key={key}
                type="button"
                variant={primary ? "default" : "outline"}
                className={cn(
                  "ds-control-box ds-confirmation-control",
                  !primary && "ds-outline-action",
                )}
                onClick={() => onAction(copy.actionDone(copy.actions[key]))}
              >
                {copy.actions[key]}
              </Button>
            ))}
          </div>
        ) : null}
        <StatusMonitor
          title={copy.history}
          history={toHistoryBars(sampleHistory(row.ruleId), 90)}
          formatTime={(iso) => fmt.format(new Date(iso))}
        />
      </div>

      <div className="min-w-0 space-y-3">
        <h4 className="ds-heading">{copy.steps}</h4>
        {!slot.runId ? (
          <p className="ds-body text-muted-foreground">{copy.planned}</p>
        ) : steps.length === 0 ? (
          <p className="ds-body text-muted-foreground">{copy.noSteps}</p>
        ) : (
          <Timeline>
            {steps.map((step, index) => (
              <TimelineItem
                key={step.key}
                marker={index + 1}
                status={step.status}
                last={index === steps.length - 1}
              >
                <TimelineHeader>
                  <TimelineTitle>{step.title}</TimelineTitle>
                  <TimelineMeta>
                    {[
                      step.startedAt ? fmt.format(new Date(step.startedAt)) : null,
                      step.seconds !== null ? copy.seconds(step.seconds) : null,
                      step.status === "pending" || step.status === "skipped"
                        ? null
                        : step.location === "device"
                          ? copy.device
                          : copy.external,
                      step.modelCalls ? copy.calls(step.modelCalls) : null,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </TimelineMeta>
                </TimelineHeader>
                {step.outputs.length ? (
                  <TimelineDescription>
                    {step.outputs.map((output) => output.label).join(" · ")}
                  </TimelineDescription>
                ) : null}
                {step.failure ? (
                  <div className="mt-2 space-y-2">
                    <p className="ds-meta font-medium">{copy.evidence}</p>
                    <ImageZoom className="overflow-hidden rounded-lg border">
                      {/* Synthetic screenshot; a real run would load the redacted capture by file id. */}
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img
                        src={sampleScreenshot}
                        alt={`${row.label} ${copy.evidence}`}
                        className="block h-auto w-full"
                      />
                    </ImageZoom>
                    {step.failure.guess ? (
                      <div className="border-input space-y-1 rounded-lg border border-dashed p-3">
                        <span className="text-muted-foreground border-input inline-flex min-h-6 items-center rounded-[4px] border border-dashed px-2 text-xs leading-4">
                          {copy.guess}
                        </span>
                        <p className="ds-body">{step.failure.guess.text}</p>
                        <p className="ds-meta">
                          {copy.evidenceBasis}: {step.failure.guess.evidence}. {copy.guessNote}
                        </p>
                      </div>
                    ) : null}
                  </div>
                ) : null}
              </TimelineItem>
            ))}
          </Timeline>
        )}
      </div>
    </section>
  );
}
