"use client";

import { useId, useState } from "react";
import { useLocale } from "next-intl";
import { CalendarClock } from "lucide-react";
import { Label, Switch } from "@/components/ui";
import { scheduleMessages } from "./schedule-messages";
import { ScheduleRun, scenarios, type ScheduleScenario } from "./schedule-run";

export function ScheduleStory() {
  const copy = scheduleMessages[useLocale() === "ko" ? "ko" : "en"];
  const [enabled, setEnabled] = useState(true);
  const [scenario, setScenario] = useState<ScheduleScenario>("waiting");
  const enabledId = useId();
  const scenarioId = useId();

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Label htmlFor={scenarioId}>{copy.scenario}</Label>
        <select
          id={scenarioId}
          className="ds-control ds-control-text ds-control-box bg-card max-w-full rounded-md border px-3"
          value={scenario}
          onChange={(event) => {
            const next = scenarios.find((value) => value === event.currentTarget.value);
            if (next) setScenario(next);
          }}
        >
          {scenarios.map((value) => (
            <option key={value} value={value}>
              {copy[value]}
            </option>
          ))}
        </select>
      </div>
      <article className="ds-surface space-y-4">
        <div className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
            <h3 className="ds-heading flex items-start gap-2">
              <CalendarClock aria-hidden="true" className="mt-1 size-4 shrink-0" />
              {copy.title}
            </h3>
            <Label htmlFor={enabledId} className="flex min-h-8 cursor-pointer items-center gap-2">
              <Switch
                id={enabledId}
                aria-label={copy.toggle}
                className="h-6"
                checked={enabled}
                onCheckedChange={setEnabled}
              />
              {enabled ? copy.enabled : copy.disabled}
            </Label>
          </div>
          <p className="ds-meta text-muted-foreground break-words">
            {copy.room} · {copy.source}
          </p>
          <dl className="space-y-1">
            <dt className="ds-meta text-muted-foreground">{copy.nextRun}</dt>
            <dd className="ds-body">
              {enabled ? (
                <time dateTime="2026-11-30T09:00:00+09:00">{copy.nextDate} · Asia/Seoul</time>
              ) : (
                copy.noNextRun
              )}
            </dd>
          </dl>
        </div>
        <ScheduleRun key={scenario} scenario={scenario} copy={copy} />
      </article>
    </div>
  );
}
