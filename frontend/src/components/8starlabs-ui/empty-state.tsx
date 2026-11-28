/**
 * Adapted from 8starlabs UI Empty State (MIT, see ./LICENSE): https://ui.8starlabs.com/docs/components/empty-state
 * pooka changes: one icon on two quiet rings without the orbiting icons, the project Button,
 * 16/24 title and 14/20 description, at most one primary and one secondary action.
 */
import type { LucideIcon } from "lucide-react";
import type { ComponentProps, HTMLAttributes } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

type Action = Omit<ComponentProps<typeof Button>, "children" | "variant"> & { label: string };

function ActionButton({
  action: { label, className, ...rest },
  secondary,
}: {
  action: Action;
  secondary?: boolean;
}) {
  return (
    <Button
      size="sm"
      variant={secondary ? "outline" : "default"}
      className={cn(
        "h-auto min-h-8 max-w-full wrap-anywhere whitespace-normal",
        secondary && "border-border",
        className,
      )}
      {...rest}
    >
      {label}
    </Button>
  );
}

export type EmptyStateProps = HTMLAttributes<HTMLDivElement> & {
  icon: LucideIcon;
  title: string;
  description?: string;
  primaryAction?: Action;
  secondaryAction?: Action;
};

export default function EmptyState({
  icon: Icon,
  title,
  description,
  primaryAction,
  secondaryAction,
  className,
  ...props
}: EmptyStateProps) {
  return (
    <div
      className={cn("flex flex-col items-center gap-4 px-4 py-8 text-center", className)}
      {...props}
    >
      <div aria-hidden className="relative grid size-24 place-items-center">
        <span className="border-border absolute inset-0 rounded-full border opacity-60" />
        <span className="border-border absolute inset-4 rounded-full border" />
        <span className="bg-muted text-foreground relative grid size-10 place-items-center rounded-lg">
          <Icon size={20} strokeWidth={1.75} />
        </span>
      </div>
      <div className="flex max-w-80 flex-col gap-1">
        <p className="text-base leading-6 font-semibold text-balance">{title}</p>
        {description ? (
          <p className="text-muted-foreground text-sm leading-5 text-pretty">{description}</p>
        ) : null}
      </div>
      {primaryAction || secondaryAction ? (
        <div className="flex flex-wrap justify-center gap-2">
          {primaryAction ? <ActionButton action={primaryAction} /> : null}
          {secondaryAction ? <ActionButton action={secondaryAction} secondary /> : null}
        </div>
      ) : null}
    </div>
  );
}
