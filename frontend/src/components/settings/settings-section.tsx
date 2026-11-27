import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

interface SectionCardProps {
  title: string;
  description?: string;
  action?: ReactNode;
  children?: ReactNode;
}

export function SectionCard({ title, description, action, children }: SectionCardProps) {
  return (
    <section className="border-border bg-card rounded-card border">
      <header className="border-border flex flex-wrap items-start justify-between gap-3 border-b p-3">
        <div className="min-w-0 flex-[1_1_10rem]">
          <h2 className="text-heading text-foreground text-balance">{title}</h2>
          {description && <p className="text-meta text-muted-foreground mt-1">{description}</p>}
        </div>
        {action && <div className="max-w-full min-w-0">{action}</div>}
      </header>
      {children && <div className="p-3">{children}</div>}
    </section>
  );
}

interface SettingsSectionProps {
  title: string;
  description?: string;
  /** Right-aligned action (e.g. "Save changes" button). */
  action?: ReactNode;
  /** Subdued danger styling for destructive sections. */
  danger?: boolean;
  children: ReactNode;
  className?: string;
}

export function SettingsSection({
  title,
  description,
  action,
  danger,
  children,
  className,
}: SettingsSectionProps) {
  return (
    <section
      className={cn(
        "bg-card rounded-card border p-3",
        danger ? "border-status-danger/30 bg-status-danger/5" : "border-border",
        className,
      )}
    >
      <header
        className={cn("flex flex-wrap items-start justify-between gap-3", children ? "mb-3" : "")}
      >
        <div className="min-w-0 flex-[1_1_10rem]">
          <h2
            className={cn(
              "text-heading text-balance",
              danger ? "text-status-danger" : "text-foreground",
            )}
          >
            {title}
          </h2>
          {description && <p className="text-body text-muted-foreground mt-1">{description}</p>}
        </div>
        {action && <div className="max-w-full min-w-0">{action}</div>}
      </header>
      {children}
    </section>
  );
}

interface SettingsRowProps {
  label: string;
  description?: string;
  /** Form/control on the right. */
  control: ReactNode;
  className?: string;
}

export function SettingsRow({ label, description, control, className }: SettingsRowProps) {
  return (
    <div
      className={cn(
        "border-border flex flex-wrap items-start justify-between gap-3 border-t pt-4 first:border-0 first:pt-0",
        className,
      )}
    >
      <div className="min-w-0 flex-[1_1_10rem]">
        <p className="text-body text-foreground font-medium">{label}</p>
        {description && <p className="text-meta text-muted-foreground mt-1">{description}</p>}
      </div>
      <div className="max-w-full min-w-0">{control}</div>
    </div>
  );
}
