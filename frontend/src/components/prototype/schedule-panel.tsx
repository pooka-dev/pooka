"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useId } from "react";
import { CalendarClock, ChevronRight, Globe, Link2, LoaderCircle, Play } from "lucide-react";
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
  Button,
  Card,
  Input,
  Label,
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
  Switch,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
} from "@/components/ui";
import { cn } from "@/lib/utils";

export type PrototypeSchedule = {
  enabled: boolean;
  cadence: "weekly" | "daily" | "weekdays";
  weekday: number;
  time: string;
};

export type PrototypeRun = {
  id: string;
  time: string;
  status: "success" | "no-change" | "login-needed" | "running" | "cancelled" | "failed";
  summary: string;
};

type SchedulePanelProps = {
  title: string;
  schedule: PrototypeSchedule;
  onScheduleChange: (value: PrototypeSchedule) => void;
  sources: { id: string; title: string; detail: string }[];
  runs: PrototypeRun[];
  onRun: () => void;
  running: boolean;
  onOpenSource: (id: string) => void;
};

const WEEKDAYS = ["일요일", "월요일", "화요일", "수요일", "목요일", "금요일", "토요일"];
const CADENCES = [
  { value: "weekly", label: "매주" },
  { value: "daily", label: "매일" },
  { value: "weekdays", label: "평일" },
] as const;

const SEOUL_TIME_ZONE = "Asia/Seoul";
const SEOUL_HOUR_OFFSET = 9;
// Anchor the example to 2026-11-25 at 09:00 KST in every renderer time zone.
const PROTOTYPE_NOW = Date.UTC(2026, 10, 25);
const runDateFormatter = (locale: string) => new Intl.DateTimeFormat(locale, {
  timeZone: SEOUL_TIME_ZONE,
  month: "long",
  day: "numeric",
  weekday: "short",
});

const fieldClass =
  "h-8 min-w-0 border-[#2c3139] bg-[#181b21] px-2.5 text-xs text-[#e8ecf2] focus:ring-[#8ee0b9] focus-visible:ring-[#8ee0b9]";
const menuClass = "border-[#2c3139] bg-[#20242b] text-[#e8ecf2]";
const itemClass = "text-xs focus:bg-[#343b44] focus:text-[#e8ecf2]";
const tabClass =
  "flex-1 text-xs text-[#a4adbb] data-[state=active]:bg-[#292e36] data-[state=active]:text-[#e8ecf2] focus-visible:ring-[#8ee0b9]";

const runStatus = {
  success: { label: "완료", color: "bg-[#8ee0b9]/10 text-[#8ee0b9]" },
  "no-change": { label: "변경 없음", color: "bg-[#343b44] text-[#c8d0dc]" },
  "login-needed": { label: "로그인 대기", color: "bg-[#eab879]/10 text-[#eab879]" },
  running: { label: "실행 중", color: "bg-[#8cc7f5]/10 text-[#8cc7f5]" },
  cancelled: { label: "취소됨", color: "bg-[#343b44] text-[#c8d0dc]" },
  failed: { label: "실행 실패", color: "bg-[#e48888]/10 text-[#f1a5a5]" },
} satisfies Record<PrototypeRun["status"], { label: string; color: string }>;

export function getNextRun(schedule: PrototypeSchedule): Date | null {
  if (!schedule.enabled || !/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(schedule.time)) return null;

  const hour = Number(schedule.time.slice(0, 2));
  const minute = Number(schedule.time.slice(3));
  for (let offset = 0; offset <= 7; offset += 1) {
    const day = 25 + offset;
    const weekday = new Date(Date.UTC(2026, 10, day)).getUTCDay();
    const candidate = new Date(Date.UTC(2026, 10, day, hour - SEOUL_HOUR_OFFSET, minute));
    if (candidate.getTime() <= PROTOTYPE_NOW) continue;
    if (schedule.cadence === "weekly" && weekday !== schedule.weekday) continue;
    if (schedule.cadence === "weekdays" && (weekday === 0 || weekday === 6)) continue;
    return candidate;
  }

  return null;
}

function ScheduleSettings({
  schedule,
  onScheduleChange,
}: Pick<SchedulePanelProps, "schedule" | "onScheduleChange">) {
  const ui = useWorkspaceText();
  const settingsId = useId();

  return (
    <Card className="space-y-3.5 rounded-xl border-[#2c3139] bg-[#20242b] p-3.5 text-[#e8ecf2] shadow-none">
      <div className="flex items-center justify-between gap-2 border-b border-[#2c3139] pb-3">
        <div className="space-y-1">
          <Label htmlFor={`${settingsId}-active`} className="text-[13px]">{ui("정기 실행")}
          </Label>
          <p className="text-[11px] text-[#a4adbb]">{ui("앱 실행 중 예약 시간에 확인")}</p>
        </div>
        <Switch
          id={`${settingsId}-active`}
          checked={schedule.enabled}
          onCheckedChange={(enabled) => onScheduleChange({ ...schedule, enabled })}
          className="focus-visible:ring-[#8ee0b9] focus-visible:ring-offset-[#20242b] data-[state=checked]:bg-[#8ee0b9] data-[state=unchecked]:bg-[#46505c]"
        />
      </div>

      <div className="space-y-1.5">
        <Label htmlFor={`${settingsId}-cadence`} className="text-xs text-[#a4adbb]">{ui("반복 주기")}
        </Label>
        <Select
          value={schedule.cadence}
          onValueChange={(cadence: PrototypeSchedule["cadence"]) =>
            onScheduleChange({ ...schedule, cadence })
          }
        >
          <SelectTrigger id={`${settingsId}-cadence`} className={fieldClass}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent className={menuClass}>
            {CADENCES.map(({ value, label }) => (
              <SelectItem className={itemClass} key={value} value={value}>
                {ui(label)}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      <div className={cn("grid gap-2", schedule.cadence === "weekly" && "grid-cols-2")}>
        {schedule.cadence === "weekly" && (
          <div className="min-w-0 space-y-1.5">
            <Label htmlFor={`${settingsId}-day`} className="text-xs text-[#a4adbb]">{ui("요일")}
            </Label>
            <Select
              value={String(schedule.weekday)}
              onValueChange={(weekday) =>
                onScheduleChange({ ...schedule, weekday: Number(weekday) })
              }
            >
              <SelectTrigger id={`${settingsId}-day`} className={fieldClass}>
                <SelectValue />
              </SelectTrigger>
              <SelectContent className={menuClass}>
                {WEEKDAYS.map((day, index) => (
                  <SelectItem className={itemClass} key={day} value={String(index)}>
                    {day}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        )}
        <div className="min-w-0 space-y-1.5">
          <Label htmlFor={`${settingsId}-time`} className="text-xs text-[#a4adbb]">{ui("실행 시간")}
          </Label>
          <Input
            id={`${settingsId}-time`}
            type="time"
            value={schedule.time}
            onChange={(event) => onScheduleChange({ ...schedule, time: event.target.value })}
            className={cn(fieldClass, "tabular-nums [color-scheme:dark] md:text-xs")}
          />
        </div>
      </div>
      <div className="flex items-center gap-1.5 text-[11px] leading-none text-[#a4adbb]">
        <Globe aria-hidden="true" className="size-3.5 shrink-0" />
        <span>{SEOUL_TIME_ZONE} (KST)</span>
      </div>
    </Card>
  );
}

function MonitoredSources({
  sources,
  onOpenSource,
}: Pick<SchedulePanelProps, "sources" | "onOpenSource">) {
  const ui = useWorkspaceText();
  return (
    <section aria-label={ui("확인할 출처")}>
      <h3 className="mb-2 text-xs font-medium text-[#a4adbb]">{ui("확인할 출처")}</h3>
      {sources.length > 0 ? (
        <ul className="divide-y divide-[#2c3139] overflow-hidden rounded-xl border border-[#2c3139] bg-[#20242b]">
          {sources.map((source) => (
            <li key={source.id}>
              <button
                type="button"
                onClick={() => onOpenSource(source.id)}
                className="flex w-full min-w-0 items-center gap-2.5 px-3 py-2.5 text-left transition-colors hover:bg-[#2a3038] focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-[#8ee0b9]"
              >
                <Link2 aria-hidden="true" className="size-3.5 shrink-0 text-[#8ee0b9]" />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-xs font-medium text-[#e8ecf2]">
                    {source.title}
                  </span>
                  <span className="mt-0.5 block truncate text-[11px] text-[#a4adbb]">
                    {source.detail}
                  </span>
                </span>
                <ChevronRight aria-hidden="true" className="size-3.5 shrink-0 text-[#a4adbb]" />
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="rounded-xl border border-[#2c3139] bg-[#20242b] p-3 text-xs text-[#a4adbb]">{ui("등록된 출처가 없습니다.")}
        </p>
      )}
    </section>
  );
}

function RunHistory({ runs }: { runs: PrototypeRun[] }) {
  const ui = useWorkspaceText();
  const firstRun = runs[0];
  if (!firstRun) {
    return <p className="py-3 text-xs text-[#a4adbb]">{ui("실행 기록이 없습니다.")}</p>;
  }

  return (
    <Accordion type="single" collapsible defaultValue={firstRun.id} className="space-y-2">
      {runs.map((run) => {
        const status = runStatus[run.status];
        return (
          <AccordionItem
            value={run.id}
            key={run.id}
            className="rounded-xl border border-[#2c3139] bg-[#20242b] px-3"
          >
            <AccordionTrigger className="min-w-0 gap-2 py-3 text-xs text-[#e8ecf2] hover:no-underline focus-visible:outline-2 focus-visible:outline-[#8ee0b9]">
              <span className="min-w-0 flex-1 truncate tabular-nums">{ui(run.time)}</span>
              <span className={cn("shrink-0 rounded-full px-2 py-1 text-[10px]", status.color)}>
                {ui(status.label)}
              </span>
            </AccordionTrigger>
            <AccordionContent className="pb-3 text-xs leading-relaxed break-words whitespace-pre-wrap text-[#a4adbb]">
              {ui(run.summary)}
            </AccordionContent>
          </AccordionItem>
        );
      })}
    </Accordion>
  );
}

export function SchedulePanel({
  title,
  schedule,
  onScheduleChange,
  sources,
  runs,
  onRun,
  running,
  onOpenSource,
}: SchedulePanelProps) {
  const ui = useWorkspaceText();
  const nextRun = getNextRun(schedule);
  const headingId = useId();

  return (
    <aside
      aria-labelledby={headingId}
      className="flex h-full min-h-0 w-full min-w-0 flex-col bg-[#181b21] text-[#e8ecf2]"
    >
      <header className="flex shrink-0 items-center gap-3 border-b border-[#2c3139] px-4 py-4">
        <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-[#8ee0b9]/10 text-[#8ee0b9]">
          <CalendarClock aria-hidden="true" className="size-4" />
        </span>
        <div className="min-w-0">
          <h2 id={headingId} className="text-sm font-semibold">{ui("예약 실행")}
          </h2>
          <p className="mt-0.5 truncate text-xs text-[#a4adbb]" title={title}>
            {title}
          </p>
        </div>
      </header>

      <Tabs defaultValue="settings" className="min-h-0 flex-1 overflow-y-auto px-4 py-4">
        <TabsList
          aria-label={ui("예약 관리")}
          className="h-9 w-full gap-1 border border-[#2c3139] bg-[#14171c] p-1"
        >
          <TabsTrigger className={tabClass} value="settings">{ui("설정")}
          </TabsTrigger>
          <TabsTrigger className={tabClass} value="history">{ui("실행 기록")}
          </TabsTrigger>
        </TabsList>

        <TabsContent value="settings" className="mt-4 space-y-4">
          <Card
            aria-live="polite"
            className="space-y-1.5 rounded-xl border-[#34453f] bg-[#202c28] p-3.5 text-[#e8ecf2] shadow-none"
          >
            <p className="text-[11px] font-medium text-[#8ee0b9]">{ui("다음 실행")}</p>
            {nextRun ? (
              <p className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 text-[15px] font-semibold tabular-nums">
                {runDateFormatter(ui.locale).format(nextRun)} <span>{schedule.time}</span>
              </p>
            ) : (
              <p className="text-xs text-[#c4cdd7]">
                {schedule.enabled ? ui("실행 시간을 확인하세요.") : ui("정기 실행이 꺼져 있습니다.")}
              </p>
            )}
          </Card>

          <ScheduleSettings schedule={schedule} onScheduleChange={onScheduleChange} />
          <MonitoredSources sources={sources} onOpenSource={onOpenSource} />
        </TabsContent>

        <TabsContent value="history" className="mt-4">
          <RunHistory runs={runs} />
        </TabsContent>
      </Tabs>

      <footer className="shrink-0 border-t border-[#2c3139] px-4 py-3.5">
        <Button
          type="button"
          onClick={onRun}
          disabled={running || sources.length === 0}
          className="w-full bg-[#8ee0b9] text-[#15221b] hover:bg-[#a8eacb] focus-visible:ring-[#8ee0b9]"
        >
          {running ? (
            <LoaderCircle aria-hidden="true" className="motion-safe:animate-spin" />
          ) : (
            <Play aria-hidden="true" />
          )}
          {running ? ui("실행 중") : ui("지금 실행")}
        </Button>
      </footer>
    </aside>
  );
}
