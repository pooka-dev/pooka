"use client";

import { useEffect, useRef, useState } from "react";
import { CircleCheck, Clock3, LogIn, TriangleAlert } from "lucide-react";
import { Button } from "@/components/ui";
import { cn } from "@/lib/utils";
import type { ScheduleCopy } from "./schedule-messages";

export const scenarios = ["waiting", "unchanged", "missed", "failed"] as const;
export type ScheduleScenario = (typeof scenarios)[number];

type Phase = ScheduleScenario | "running" | "skipped";

const statusIcons = {
  waiting: LogIn,
  unchanged: CircleCheck,
  missed: Clock3,
  failed: TriangleAlert,
  running: Clock3,
  skipped: Clock3,
};
const statusClasses = {
  waiting: "ds-status-warning",
  unchanged: "text-foreground",
  missed: "ds-status-warning",
  failed: "ds-status-danger",
  running: "text-foreground",
  skipped: "text-foreground",
};

export function ScheduleRun({
  scenario,
  copy,
}: {
  scenario: ScheduleScenario;
  copy: ScheduleCopy;
}) {
  const [phase, setPhase] = useState<Phase>(scenario);
  const [runNumber, setRunNumber] = useState(14);
  const heading = useRef<HTMLHeadingElement>(null);
  const StatusIcon = statusIcons[phase];

  useEffect(() => {
    if (phase !== "running") return;
    const timer = window.setTimeout(() => setPhase("unchanged"), 850);
    return () => window.clearTimeout(timer);
  }, [phase]);

  function moveRun(nextPhase: "running" | "skipped", newRun = false) {
    if (newRun) setRunNumber((previous) => previous + 1);
    setPhase(nextPhase);
    heading.current?.focus();
  }

  return (
    <section aria-label={copy.latestRun} className="space-y-3 border-t pt-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 ref={heading} tabIndex={-1} className="ds-heading">
          {copy.latestRun}
        </h4>
        <p className="ds-code text-muted-foreground">web-{runNumber}</p>
      </div>
      <div className="bg-muted space-y-2 rounded-lg p-3">
        <p
          role="status"
          className={cn("ds-body flex items-start gap-2 font-medium", statusClasses[phase])}
        >
          <StatusIcon aria-hidden="true" className="mt-1 size-4 shrink-0" />
          {copy[phase]}
        </p>
        <p className="ds-body">{copy[`${phase}Hint`]}</p>
        {phase === "waiting" && (
          <Button
            type="button"
            className="ds-control-box ds-confirmation-control"
            onClick={() => moveRun("running")}
          >
            {copy.resume}
          </Button>
        )}
        {phase === "missed" && (
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              className="ds-control-box ds-confirmation-control"
              onClick={() => moveRun("running", true)}
            >
              {copy.runOnce}
            </Button>
            <Button
              type="button"
              variant="outline"
              className="ds-outline-action ds-control-box ds-confirmation-control"
              onClick={() => moveRun("skipped")}
            >
              {copy.skip}
            </Button>
          </div>
        )}
        {phase === "failed" && (
          <Button
            type="button"
            className="ds-control-box ds-confirmation-control"
            onClick={() => moveRun("running", true)}
          >
            {copy.retry}
          </Button>
        )}
      </div>
    </section>
  );
}
