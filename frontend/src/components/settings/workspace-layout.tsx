"use client";

import { useEffect, useId, useRef, useState } from "react";
import { Check, SlidersHorizontal } from "lucide-react";
import { useTranslations } from "next-intl";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { initializeWorkspaceView, useWorkspaceViewStore } from "@/stores/workspace-view-store";

const readingWidths = ["focused", "standard", "full"] as const;
const widths = ["narrow", "standard", "wide"] as const;
const densities = ["compact", "standard", "comfortable"] as const;

function ChoiceGroup<T extends string>({
  label,
  choices,
  current,
  text,
  onChange,
  disabled,
}: {
  label: string;
  choices: readonly T[];
  current: T;
  text: (choice: T) => string;
  onChange: (choice: T) => void;
  disabled: boolean;
}) {
  const name = useId();
  return (
    <fieldset className="min-w-0" disabled={disabled}>
      <legend className="text-body mb-1.5 font-medium">{label}</legend>
      <div className="border-border bg-muted flex flex-wrap gap-0.5 rounded-md border p-0.5">
        {choices.map((choice) => (
          <label key={choice} className="min-w-0 flex-auto cursor-pointer">
            <input
              className="peer sr-only"
              type="radio"
              name={name}
              value={choice}
              checked={current === choice}
              onChange={() => onChange(choice)}
            />
            <span className="text-body text-muted-foreground peer-checked:bg-card peer-checked:text-foreground peer-checked:shadow-raised peer-focus-visible:outline-ring min-h-control flex items-center justify-center gap-1 rounded-sm px-2 py-1 peer-focus-visible:outline-2 peer-focus-visible:-outline-offset-2 peer-disabled:opacity-60 pointer-coarse:min-h-11">
              {current === choice && <Check className="size-3.5 shrink-0" aria-hidden="true" />}
              {text(choice)}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export function WorkspaceLayoutControls() {
  const t = useTranslations("appearance.workspaceLayout");
  const { roomWidth, density, readingWidth, ready, error, setView, resetView } =
    useWorkspaceViewStore();
  useEffect(() => {
    initializeWorkspaceView();
  }, []);
  return (
    <div className="grid min-w-0 gap-3">
      <ChoiceGroup
        label={t("width")}
        choices={widths}
        current={roomWidth}
        text={(choice) => t(choice)}
        onChange={(value) => setView({ roomWidth: value })}
        disabled={!ready}
      />
      <ChoiceGroup
        label={t("density")}
        choices={densities}
        current={density}
        text={(choice) => t(choice)}
        onChange={(value) => setView({ density: value })}
        disabled={!ready}
      />
      <ChoiceGroup
        label={t("reading")}
        choices={readingWidths}
        current={readingWidth}
        text={(choice) => t(choice)}
        onChange={(value) => setView({ readingWidth: value })}
        disabled={!ready}
      />
      {error && (
        <p role="status" className="text-meta text-status-danger">
          {t("error")}
        </p>
      )}
      <Button
        type="button"
        size="compact"
        variant="ghost"
        className="justify-self-start pointer-coarse:min-h-11"
        onClick={resetView}
        disabled={
          !ready ||
          (!error &&
            roomWidth === "standard" &&
            density === "standard" &&
            readingWidth === "standard")
        }
      >
        {t("reset")}
      </Button>
    </div>
  );
}

export function WorkspaceLayoutButton() {
  const t = useTranslations("appearance.workspaceLayout");
  const [open, setOpen] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const closedOnResize = useRef(false);

  useEffect(() => {
    const button = trigger.current;
    if (!open || !button || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([entry]) => {
      if (entry && entry.contentRect.width === 0) {
        closedOnResize.current = true;
        setOpen(false);
      }
    });
    observer.observe(button);
    return () => observer.disconnect();
  }, [open]);

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button
          ref={trigger}
          type="button"
          variant="ghost"
          size="icon-sm"
          className="shrink-0 pointer-coarse:size-11"
          aria-label={t("title")}
          title={t("title")}
        >
          <SlidersHorizontal aria-hidden="true" />
        </Button>
      </PopoverTrigger>
      <PopoverContent
        align="start"
        onCloseAutoFocus={(event) => {
          if (
            !closedOnResize.current &&
            trigger.current?.isConnected &&
            (trigger.current.checkVisibility?.() ?? true)
          )
            return;
          closedOnResize.current = false;
          event.preventDefault();
          const opener = document.querySelector<HTMLElement>("[data-room-list-opener]");
          const target =
            opener && (opener.checkVisibility?.() ?? true)
              ? opener
              : document.querySelector<HTMLElement>("[data-chat-room-heading]");
          target?.focus({ preventScroll: true });
        }}
        collisionPadding={8}
        aria-label={t("title")}
        className="[max-height:var(--radix-popover-content-available-height)] w-[20rem] max-w-[calc(100vw-1rem)] overflow-auto"
      >
        <h3 className="text-heading mb-3">{t("title")}</h3>
        <WorkspaceLayoutControls />
      </PopoverContent>
    </Popover>
  );
}
