import type {
  IsoDateTime,
  MonitorView,
  RunDetail,
  RunStep,
  RunStepKey,
  RunView,
  ScheduleOccurrence,
} from "./contract";
import { describeScheduleStatus, type ScheduleStatusInfo } from "./status";

/** Date and minute-of-day of an instant in an IANA zone (the rule's zone, not the device's). */
export function zonedParts(iso: IsoDateTime, timeZone: string): { date: string; minutes: number } {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date(iso));
  const get = (type: Intl.DateTimeFormatPartTypes) =>
    parts.find((p) => p.type === type)?.value ?? "00";
  return {
    date: `${get("year")}-${get("month")}-${get("day")}`,
    minutes: Number(get("hour")) * 60 + Number(get("minute")),
  };
}

function minutesBetween(start: IsoDateTime, end: IsoDateTime): number {
  return Math.max(0, (new Date(end).getTime() - new Date(start).getTime()) / 60000);
}

// ---------------------------------------------------------------------------
// Run history bars (Status Monitor)

export interface HistoryBar {
  key: string;
  status: ScheduleStatusInfo | null;
  at: IsoDateTime | null;
  summary: string;
}

export interface HistorySummary {
  bars: HistoryBar[];
  success: number;
  attention: number;
  neutral: number;
  /** Share of finished runs without attention, 0–100; null when nothing ran. */
  rate: number | null;
}

/** Oldest → newest bars padded on the left; history arrives newest first. */
export function toHistoryBars(runs: RunView[], slots = 30): HistorySummary {
  const recent = runs.slice(0, slots).reverse();
  const bars: HistoryBar[] = recent.map((run) => ({
    key: run.id,
    status: describeScheduleStatus(run.status),
    at: run.planned_at ?? run.created_at,
    summary: run.summary,
  }));
  const padding = Array.from({ length: Math.max(0, slots - bars.length) }, (_, i) => ({
    key: `empty-${i}`,
    status: null,
    at: null,
    summary: "",
  }));
  const counted = bars.filter((bar) => bar.status && bar.status.group !== "running");
  const attention = counted.filter((bar) => bar.status?.group === "attention").length;
  const success = counted.filter((bar) => bar.status?.tone === "success").length;
  return {
    bars: [...padding, ...bars],
    success,
    attention,
    neutral: counted.length - success - attention,
    rate: counted.length ? Math.round(((counted.length - attention) / counted.length) * 100) : null,
  };
}

// ---------------------------------------------------------------------------
// Day timeline (rows = rules, slots = occurrences on one day in the rule's zone)

/** Slots without start and finish times are drawn at this minimum width. */
export const MIN_SLOT_MINUTES = 15;

export interface TimelineSlot {
  key: string;
  occurrence: string;
  runId: string | null;
  startMinutes: number;
  durationMinutes: number;
  status: ScheduleStatusInfo;
  plannedAt: IsoDateTime;
}

export interface TimelineRow {
  ruleId: string;
  label: string;
  roomTitle: string;
  timeZone: string;
  slots: TimelineSlot[];
}

export function toDayTimeline(
  occurrences: ScheduleOccurrence[],
  day: string,
  ruleNames: Record<string, string>,
): TimelineRow[] {
  const rows = new Map<string, TimelineRow>();
  for (const item of occurrences) {
    const planned = zonedParts(item.planned_at, item.timezone);
    if (planned.date !== day) continue;
    const row = rows.get(item.rule_id) ?? {
      ruleId: item.rule_id,
      label: ruleNames[item.rule_id] ?? item.rule_id,
      roomTitle: item.room.title,
      timeZone: item.timezone,
      slots: [],
    };
    const ran =
      item.started_at && item.finished_at ? minutesBetween(item.started_at, item.finished_at) : 0;
    row.slots.push({
      key: `${item.rule_id}:${item.occurrence}`,
      occurrence: item.occurrence,
      runId: item.run_id,
      startMinutes: planned.minutes,
      durationMinutes: Math.max(MIN_SLOT_MINUTES, Math.ceil(ran)),
      status: describeScheduleStatus(item.status),
      plannedAt: item.planned_at,
    });
    rows.set(item.rule_id, row);
  }
  return [...rows.values()]
    .map((row) => ({ ...row, slots: row.slots.sort((a, b) => a.startMinutes - b.startMinutes) }))
    .sort((a, b) => (a.slots[0]?.startMinutes ?? 0) - (b.slots[0]?.startMinutes ?? 0));
}

/** Counts per day for the date picker: total occurrences and those needing attention. */
export function countByDay(
  occurrences: ScheduleOccurrence[],
): Record<string, { total: number; attention: number }> {
  const counts: Record<string, { total: number; attention: number }> = {};
  for (const item of occurrences) {
    const { date } = zonedParts(item.planned_at, item.timezone);
    const entry = (counts[date] ??= { total: 0, attention: 0 });
    entry.total += 1;
    if (describeScheduleStatus(item.status).group === "attention") entry.attention += 1;
  }
  return counts;
}

/**
 * Until the backend serves G2, build occurrences from the current API: each rule's
 * `next_due` as a planned slot plus its history. Run times fall back to `created_at`.
 */
export function occurrencesFromCurrentApi(
  rules: Array<MonitorView & { room: { id: string; title: string } }>,
  history: Record<string, RunView[]>,
): ScheduleOccurrence[] {
  return rules.flatMap((rule) => [
    ...(history[rule.id] ?? []).map((run) => ({
      rule_id: rule.id,
      room: rule.room,
      occurrence: run.occurrence ?? run.created_at,
      planned_at: run.planned_at ?? run.created_at,
      timezone: rule.timezone,
      run_id: run.id,
      status: describeScheduleStatus(run.status).unknown
        ? ("READY" as const)
        : (run.status as ScheduleOccurrence["status"]),
      started_at: run.started_at ?? null,
      finished_at: run.finished_at ?? null,
    })),
    ...(rule.enabled
      ? [
          {
            rule_id: rule.id,
            room: rule.room,
            occurrence: rule.next_due,
            planned_at: rule.next_due,
            timezone: rule.timezone,
            run_id: null,
            status: "PLANNED" as const,
            started_at: null,
            finished_at: null,
          },
        ]
      : []),
  ]);
}

// ---------------------------------------------------------------------------
// Run steps (vertical Timeline)

export const RUN_STEP_LABELS: Record<RunStepKey, string> = {
  open: "포털 열기",
  read: "가격표 읽기",
  compare: "지난 회차와 비교",
  summarize: "변경분 요약",
  save: "리포트 저장",
};

export interface StepItem {
  key: RunStepKey;
  title: string;
  status: RunStep["status"];
  startedAt: IsoDateTime | null;
  seconds: number | null;
  location: RunStep["location"];
  outputs: RunStep["outputs"];
  modelCalls: number;
  /** The step where a failed run stopped; the guess is shown here, never as the status. */
  failure: RunDetail["failure"];
}

export function toStepItems(detail: RunDetail): StepItem[] {
  return detail.steps.map((step) => ({
    key: step.key,
    title: RUN_STEP_LABELS[step.key],
    status: step.status,
    startedAt: step.started_at,
    seconds:
      step.started_at && step.finished_at
        ? Math.round(minutesBetween(step.started_at, step.finished_at) * 60)
        : null,
    location: step.location,
    outputs: step.outputs,
    modelCalls: step.model_calls,
    failure: detail.failure?.stopped_step === step.key ? detail.failure : null,
  }));
}
