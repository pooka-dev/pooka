"use client";

import { useRef } from "react";
import { Ellipsis, FolderOpen, Settings, SlidersHorizontal } from "lucide-react";
import { useTranslations } from "next-intl";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { hasDesktopFolderBridge, openDesktopFolder } from "@/lib/desktop-folders";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { useSettingsViewStore } from "@/stores/settings-view-store";

/** Opens display settings in the full-window settings layer; the chat stays as it was. */
export function AppearanceSettingsButton({
  compact = false,
  workspacePath,
}: {
  compact?: boolean;
  workspacePath?: string | null;
}) {
  const t = useTranslations("appearance");
  const ui = useWorkspaceText();
  const open = useSettingsViewStore((state) => state.open);
  const opener = useRef<HTMLButtonElement>(null);

  if (!compact) return (
    <Button ref={opener} variant="ghost" size="icon" className="text-muted-foreground"
      aria-label={t("title")} aria-haspopup="dialog" title={t("title")}
      onClick={(event) => open("appearance", event.currentTarget)}>
      <Settings aria-hidden="true" />
    </Button>
  );

  return (
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <Button ref={opener} type="button" size="icon-sm" variant="ghost" aria-label={ui("채팅 더 보기")} title={ui("채팅 더 보기")}>
          <Ellipsis aria-hidden="true" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" onCloseAutoFocus={(event) => {
        if (useSettingsViewStore.getState().section) event.preventDefault();
      }}>
        {workspacePath && hasDesktopFolderBridge() && (
          <DropdownMenuItem onSelect={() => void openDesktopFolder(workspacePath)}>
            <FolderOpen aria-hidden="true" /> {ui("대화 폴더 열기")}
          </DropdownMenuItem>
        )}
        <DropdownMenuItem onSelect={() => open("appearance", opener.current)}>
          <SlidersHorizontal aria-hidden="true" /> {t("title")}
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={() => open("runners", opener.current)}>
          <Settings aria-hidden="true" /> {ui("설정")}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
