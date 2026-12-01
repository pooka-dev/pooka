"use client";

import * as Dialog from "@radix-ui/react-dialog";
import { Settings, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { Button } from "@/components/ui/button";
import { DialogOverlay } from "@/components/ui/dialog";
import { ControlTooltip } from "@/components/ui/tooltip";
import { AppearanceSettings } from "./appearance-settings";

export function AppearanceSettingsButton({ compact = false }: { compact?: boolean }) {
  const t = useTranslations("appearance");
  const trigger = (
    <Dialog.Trigger asChild>
      <Button
        variant="ghost"
        size={compact ? "icon-sm" : "icon"}
        className="text-muted-foreground"
        aria-label={t("title")}
        title={compact ? undefined : t("title")}
      >
        <Settings aria-hidden="true" />
      </Button>
    </Dialog.Trigger>
  );

  return (
    <Dialog.Root>
      {compact ? <ControlTooltip label={t("title")}>{trigger}</ControlTooltip> : trigger}
      <Dialog.Portal>
        <DialogOverlay className="z-[54]" />
        <Dialog.Content
          aria-describedby={undefined}
          className="bg-background rounded-dialog shadow-dialog fixed top-1/2 left-1/2 z-[55] grid max-h-[calc(100dvh-1.5rem)] w-[calc(100%_-_1.5rem)] max-w-[46rem] -translate-x-1/2 -translate-y-1/2 grid-rows-[auto_minmax(0,1fr)] border"
        >
          <header className="border-workspace-divider flex min-w-0 items-center justify-between gap-2 border-b px-4 py-2">
            <Dialog.Title className="text-title min-w-0 wrap-anywhere">{t("title")}</Dialog.Title>
            <Dialog.Close asChild>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="shrink-0 pointer-coarse:size-11"
                aria-label={t("close")}
              >
                <X aria-hidden="true" />
              </Button>
            </Dialog.Close>
          </header>
          <div className="min-h-0 min-w-0 overflow-y-auto overscroll-contain p-4">
            <AppearanceSettings />
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
