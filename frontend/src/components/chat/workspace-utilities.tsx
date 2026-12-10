"use client";

import { Search, Settings } from "lucide-react";
import { useTranslations } from "next-intl";
import { AccountMenu } from "@/components/layout/header";
import { Button } from "@/components/ui/button";
import { useSettingsViewStore } from "@/stores/settings-view-store";
import { cn } from "@/lib/utils";

export function WorkspaceUtilities({
  placement = "sidebar",
}: {
  placement?: "sidebar" | "toolbar";
}) {
  const t = useTranslations("nav");
  const openSettings = useSettingsViewStore((state) => state.open);
  return (
    <div className={cn(
      "flex shrink-0 items-center gap-1",
      placement === "sidebar" && "border-workspace-divider mt-auto min-h-bar border-t px-2",
    )}>
      <AccountMenu workspace />
      {placement === "toolbar" && <Button type="button" variant="ghost" size="icon-sm"
        className="text-muted-foreground pointer-coarse:size-11" aria-label={t("settings")} title={t("settings")}
        aria-haspopup="dialog" onClick={(event) => openSettings("runners", event.currentTarget)}>
        <Settings aria-hidden="true" />
      </Button>}
      <Button
        type="button"
        variant="ghost"
        size="icon-sm"
        aria-label={t("search")}
        title={t("search")}
        className={cn("text-muted-foreground pointer-coarse:size-11", placement === "sidebar" && "ml-auto")}
        onClick={(event) =>
          window.dispatchEvent(new CustomEvent("command-palette:open", { detail: event.currentTarget }))
        }
      >
        <Search aria-hidden="true" />
      </Button>
    </div>
  );
}
