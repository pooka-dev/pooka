/**
 * Adapted from 8starlabs UI Timeline (MIT, see ./LICENSE): https://ui.8starlabs.com/docs/components/timeline
 * pooka changes: only the vertical, non-alternating layout used for run steps; an ordered list
 * with a 24px numbered marker on a 2px rail; marker tones follow the run step status; the
 * current step is marked with aria-current.
 */
import type { HTMLAttributes, LiHTMLAttributes, ReactNode } from "react";

import type { RunStepStatus } from "@/lib/schedule/contract";
import { cn } from "@/lib/utils";

export type TimelineProps = HTMLAttributes<HTMLOListElement>;

export default function Timeline({ className, ...props }: TimelineProps) {
  return <ol className={cn("flex flex-col", className)} {...props} />;
}

const markerTone: Record<RunStepStatus, string> = {
  done: "bg-muted text-foreground",
  running: "bg-primary text-primary-foreground",
  stopped:
    "bg-[color-mix(in_oklab,var(--color-status-danger)_12%,var(--color-card))] text-status-danger",
  skipped: "border border-dashed border-border text-muted-foreground",
  pending: "border border-border text-muted-foreground",
};

export type TimelineItemProps = LiHTMLAttributes<HTMLLIElement> & {
  marker: ReactNode;
  status: RunStepStatus;
  /** Hide the rail below the last item. */
  last?: boolean;
};

export function TimelineItem({
  marker,
  status,
  last,
  className,
  children,
  ...props
}: TimelineItemProps) {
  return (
    <li
      aria-current={status === "running" || status === "stopped" ? "step" : undefined}
      className={cn("relative grid grid-cols-[1.5rem_minmax(0,1fr)] gap-x-3", className)}
      {...props}
    >
      <span
        aria-hidden
        className={cn(
          "z-10 inline-flex size-6 items-center justify-center rounded-full text-xs leading-4 font-semibold tabular-nums",
          markerTone[status],
        )}
      >
        {marker}
      </span>
      {!last ? (
        <span
          aria-hidden
          className="bg-border absolute top-7 bottom-1 left-3 w-0.5 -translate-x-1/2 rounded-full"
        />
      ) : null}
      <div className={cn("min-w-0", !last && "pb-4")}>{children}</div>
    </li>
  );
}

export const TimelineHeader = ({ className, ...props }: HTMLAttributes<HTMLDivElement>) => (
  <div
    className={cn(
      "flex min-h-6 flex-wrap items-baseline justify-between gap-x-3 gap-y-1",
      className,
    )}
    {...props}
  />
);

export const TimelineTitle = ({
  className,
  children,
  ...props
}: HTMLAttributes<HTMLHeadingElement>) => (
  <h4 className={cn("text-sm leading-5 font-semibold text-balance", className)} {...props}>
    {children}
  </h4>
);

export const TimelineMeta = ({ className, ...props }: HTMLAttributes<HTMLParagraphElement>) => (
  <p className={cn("text-muted-foreground text-xs leading-4 tabular-nums", className)} {...props} />
);

export const TimelineDescription = ({ className, ...props }: HTMLAttributes<HTMLDivElement>) => (
  <div className={cn("mt-1 text-sm leading-5 text-pretty", className)} {...props} />
);
