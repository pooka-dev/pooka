/**
 * Adapted from Kibo UI Status (MIT, see ../LICENSE): https://www.kibo-ui.com/components/status
 * pooka changes: design-system tones on a 10% tint instead of Badge colors, no ping animation,
 * 24px (20px in tables) chip with `text-meta` (11/15 at the 12px default).
 */
import type { HTMLAttributes } from "react";

import type { ScheduleTone } from "@/lib/schedule/status";
import { cn } from "@/lib/utils";

const toneClasses: Record<ScheduleTone, string> = {
  warning: "text-status-warning bg-current/10",
  danger: "text-status-danger bg-current/10",
  success: "text-status-success bg-current/10",
  neutral: "text-muted-foreground bg-muted",
};

export type StatusProps = HTMLAttributes<HTMLSpanElement> & {
  tone: ScheduleTone;
  /** `compact` is the 20px chip used inside table rows. */
  size?: "default" | "compact";
};

export const Status = ({ tone, size = "default", className, ...props }: StatusProps) => (
  <span
    data-tone={tone}
    className={cn(
      "inline-flex max-w-full items-center gap-1 rounded-[4px] px-2 text-meta font-medium",
      size === "default" ? "min-h-6" : "min-h-5",
      toneClasses[tone],
      className,
    )}
    {...props}
  />
);

export type StatusIndicatorProps = HTMLAttributes<HTMLSpanElement>;

/** Static dot in the chip color. The label always carries the meaning. */
export const StatusIndicator = ({ className, ...props }: StatusIndicatorProps) => (
  <span
    aria-hidden
    className={cn("size-2 shrink-0 rounded-full bg-current", className)}
    {...props}
  />
);

export type StatusLabelProps = HTMLAttributes<HTMLSpanElement>;

export const StatusLabel = ({ className, ...props }: StatusLabelProps) => (
  <span className={cn("min-w-0 truncate", className)} {...props} />
);
