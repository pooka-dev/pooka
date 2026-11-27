"use client";

import { useId } from "react";
import { Check, Monitor, Moon, Sun } from "lucide-react";
import { useTranslations } from "next-intl";

import { Button, buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { useWorkspaceViewStore } from "@/stores/workspace-view-store";

const themes = [
  { value: "light", Icon: Sun },
  { value: "dark", Icon: Moon },
  { value: "system", Icon: Monitor },
] as const;

interface ThemeToggleProps {
  variant?: "icon" | "options";
  className?: string;
}

export function ThemeToggle({ variant = "icon", className }: ThemeToggleProps) {
  const current = useWorkspaceViewStore((state) => state.theme);
  const ready = useWorkspaceViewStore((state) => state.ready);
  const setView = useWorkspaceViewStore((state) => state.setView);
  const t = useTranslations("appearance");
  const group = useId();

  if (variant === "options")
    return (
      <fieldset
        disabled={!ready}
        role="radiogroup"
        aria-labelledby={group + "-label"}
        className={cn(
          "bg-muted min-h-control rounded-card inline-flex min-w-0 flex-wrap items-center gap-0.5 p-0.5",
          className,
        )}
      >
        <legend id={group + "-label"} className="sr-only">
          {t("scheme")}
        </legend>
        {themes.map(({ value, Icon }) => (
          <label key={value}>
            <input
              type="radio"
              name={group}
              value={value}
              checked={current === value}
              onChange={() => setView({ theme: value })}
              className="peer sr-only"
            />
            <span
              className={cn(
                buttonVariants({ size: "compact", variant: "ghost" }),
                "text-muted-foreground peer-checked:bg-card peer-checked:text-foreground peer-checked:shadow-raised peer-focus-visible:outline-ring peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-disabled:opacity-60 pointer-coarse:min-h-11",
              )}
            >
              <Icon aria-hidden="true" />
              {t(value)}
              <Check aria-hidden="true" className={current === value ? undefined : "invisible"} />
            </span>
          </label>
        ))}
      </fieldset>
    );

  const choice = themes.find(({ value }) => value === current) ?? themes[2];
  const cycle = () => {
    const next = (themes.indexOf(choice) + 1) % themes.length;
    setView({ theme: themes[next]!.value });
  };

  return (
    <Button
      type="button"
      variant="ghost"
      size="icon"
      disabled={!ready}
      onClick={cycle}
      className={className}
      aria-label={t("change", { theme: t(choice.value) })}
      title={t("current", { theme: t(choice.value) })}
    >
      <choice.Icon aria-hidden="true" />
    </Button>
  );
}
