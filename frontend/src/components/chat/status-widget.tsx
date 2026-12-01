"use client";

import { CircleAlert, CircleCheck, CircleDot, LoaderCircle, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

export type StatusTone = "neutral" | "progress" | "attention" | "success" | "danger";

const tones: Record<StatusTone, { icon: typeof CircleDot; className: string }> = {
  neutral: { icon: CircleDot, className: "text-muted-foreground" },
  progress: { icon: LoaderCircle, className: "text-muted-foreground" },
  attention: { icon: CircleAlert, className: "text-status-warning" },
  success: { icon: CircleCheck, className: "text-status-success" },
  danger: { icon: TriangleAlert, className: "text-status-danger" },
};

/**
 * Chat status card: who and when, the current state, one optional line of detail and one main action.
 * The state is text, so it reads the same without color. Updates of the same item rerender this card.
 */
export function StatusWidget({ title, tone, meta, detail, code, action, kind, className }: {
  title: string;
  tone: StatusTone;
  meta?: ReactNode;
  detail?: ReactNode;
  code?: ReactNode;
  action?: ReactNode;
  kind: string;
  className?: string;
}) {
  const { icon: Icon, className: toneClass } = tones[tone];
  return (
    <section role="group" aria-label={title} data-status-widget={kind} data-status-tone={tone}
      data-text-area="widget"
      className={cn("bg-card border-workspace-divider rounded-card max-w-[36rem] min-w-0 space-y-1 border px-3 py-2", className)}>
      {meta && <p className="text-meta text-muted-foreground flex min-w-0 flex-wrap items-center gap-x-1.5">{meta}</p>}
      <p className={cn("text-body flex min-w-0 items-start gap-1.5 font-medium", toneClass)}>
        <Icon aria-hidden="true" className={cn("mt-[0.2em] size-[1.1em] shrink-0",
          tone === "progress" && "motion-safe:animate-spin")} />
        <span className="min-w-0 wrap-anywhere">{title}</span>
      </p>
      {detail && <p className="text-meta text-muted-foreground wrap-anywhere">{detail}</p>}
      {code && <p className="text-meta font-mono tabular-nums wrap-anywhere">{code}</p>}
      {action && <div className="flex flex-wrap items-center gap-1 pt-0.5">{action}</div>}
    </section>
  );
}
