"use client";

import { Ellipsis, Settings } from "lucide-react";
import { useTranslations } from "next-intl";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { ROUTES } from "@/lib/constants";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { useCliRunGuardStore } from "@/stores/cli-run-guard-store";

/** Opens the full settings page on display settings; a running chat asks before it is left. */
export function AppearanceSettingsButton({ compact = false }: { compact?: boolean }) {
  const t = useTranslations("appearance");
  const ui = useWorkspaceText();
  const router = useRouter();
  const open = () => useCliRunGuardStore.getState().guard(() => router.push(ROUTES.SETTINGS_APPEARANCE));

  if (compact) {
    return (
      <DropdownMenu modal={false}>
        <DropdownMenuTrigger asChild>
          <Button type="button" size="icon-sm" variant="ghost" aria-label={ui("채팅 더 보기")} title={ui("채팅 더 보기")}>
            <Ellipsis aria-hidden="true" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem onSelect={open}><Settings aria-hidden="true" /> {t("title")}</DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    );
  }
  return (
    <Button
      variant="ghost"
      size="icon"
      className="text-muted-foreground"
      aria-label={t("title")}
      onClick={open}
      title={t("title")}
    >
      <Settings aria-hidden="true" />
    </Button>
  );
}
