"use client";

import { Search, Settings } from "lucide-react";
import { useTranslations } from "next-intl";
import { AccountMenu } from "@/components/layout/header";
import { GuardedLink } from "@/components/layout/guarded-link";
import { Button } from "@/components/ui/button";
import { ROUTES } from "@/lib/constants";
import { cn } from "@/lib/utils";

export function WorkspaceUtilities({
  placement = "sidebar",
}: {
  placement?: "sidebar" | "toolbar";
}) {
  const t = useTranslations("nav");
  return (
    <div className={cn(
      "flex shrink-0 items-center gap-1",
      placement === "sidebar" && "border-workspace-divider mt-auto min-h-bar border-t px-2",
    )}>
      <AccountMenu workspace />
      {placement === "toolbar" && <Button asChild variant="ghost" size="icon-sm" className="text-muted-foreground pointer-coarse:size-11">
        <GuardedLink href={ROUTES.SETTINGS_APPEARANCE} aria-label={t("settings")} title={t("settings")}>
          <Settings aria-hidden="true" />
        </GuardedLink>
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
