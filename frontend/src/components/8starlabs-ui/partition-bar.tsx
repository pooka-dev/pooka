/**
 * Adapted from 8starlabs UI Partition Bar (MIT, see ./LICENSE): https://ui.8starlabs.com/docs/components/partition-bar
 * pooka changes: segments grow in proportion to their value inside the track (no overflow),
 * 8px bar with 2px gaps, foreground shades instead of primary opacity steps, and a legend
 * under the bar so small segments keep readable names and values.
 */
import type { HTMLAttributes, ReactNode } from "react";

import { cn } from "@/lib/utils";

const tone = {
  strong: "bg-foreground",
  medium: "bg-foreground/55",
  light: "bg-foreground/25",
  free: "border border-border bg-card",
  danger: "bg-status-danger",
} as const;

export type PartitionSegment = {
  value: number;
  variant?: keyof typeof tone;
  title: ReactNode;
  valueLabel: ReactNode;
};

export type PartitionBarProps = Omit<HTMLAttributes<HTMLDivElement>, "children"> & {
  segments: PartitionSegment[];
  /** Spoken summary, e.g. "16 GB 중 4.7 GB 사용". */
  label: string;
};

export default function PartitionBar({ segments, label, className, ...props }: PartitionBarProps) {
  return (
    <div className={cn("flex w-full min-w-0 flex-col gap-3", className)} {...props}>
      <div role="img" aria-label={label} className="flex h-2 w-full gap-0.5">
        {segments.map((segment, index) => (
          <span
            key={index}
            className={cn("h-full min-w-1 rounded-full", tone[segment.variant ?? "strong"])}
            style={{ flex: `${segment.value} 1 0` }}
          />
        ))}
      </div>
      <dl className="grid grid-cols-[repeat(auto-fill,minmax(8rem,1fr))] gap-x-4 gap-y-2">
        {segments.map((segment, index) => (
          <div key={index} className="flex min-w-0 items-start gap-2">
            <span
              aria-hidden
              className={cn("mt-1 size-2 shrink-0 rounded-full", tone[segment.variant ?? "strong"])}
            />
            <div className="min-w-0">
              <dt className="truncate text-xs leading-4 font-medium">{segment.title}</dt>
              <dd className="text-muted-foreground text-xs leading-4 tabular-nums">
                {segment.valueLabel}
              </dd>
            </div>
          </div>
        ))}
      </dl>
    </div>
  );
}
