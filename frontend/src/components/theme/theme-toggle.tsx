"use client";

import { useEffect, useId, useState } from "react";
import { Check, Monitor, Moon, Sun } from "lucide-react";
import { useTranslations } from "next-intl";

import { Button, buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { useThemeStore } from "@/stores/theme-store";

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
  const { theme, setTheme } = useThemeStore();
  const t = useTranslations("appearance");
  const group = useId();
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  const current = mounted ? theme : "system";

  if (variant === "options")
    return (
      <fieldset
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
              onChange={() => setTheme(value)}
              className="peer sr-only"
            />
            <span
              className={cn(
                buttonVariants({ size: "compact", variant: "ghost" }),
                "text-muted-foreground peer-checked:bg-card peer-checked:text-foreground peer-checked:shadow-raised peer-focus-visible:outline-ring peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2",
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
    setTheme(themes[next]!.value);
  };

  return (
    <Button
      type="button"
      variant="ghost"
      size="icon"
      onClick={cycle}
      className={className}
      aria-label={t("change", { theme: t(choice.value) })}
      title={t("current", { theme: t(choice.value) })}
    >
      <choice.Icon aria-hidden="true" />
    </Button>
  );
}
