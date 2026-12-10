"use client";

import { useId, useRef, useState } from "react";
import { Ellipsis, Settings } from "lucide-react";
import { useTranslations } from "next-intl";
import { Button } from "@/components/ui/button";
import { ChatDetailPanel } from "@/components/chat/chat-detail-panel";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { AppearanceSettings } from "./appearance-settings";

export function AppearanceSettingsButton({ compact = false }: { compact?: boolean }) {
  const t = useTranslations("appearance");
  const ui = useWorkspaceText();
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const opener = useRef<HTMLButtonElement>(null);
  const trigger = (
      <Button
        ref={opener}
        variant="ghost"
        size={compact ? "icon-sm" : "icon"}
        className="text-muted-foreground"
        aria-label={t("title")}
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        onClick={() => setOpen((value) => !value)}
        title={compact ? undefined : t("title")}
      >
        <Settings aria-hidden="true" />
      </Button>
  );

  return (
    <>
      {compact ? (
        <DropdownMenu modal={false}>
          <DropdownMenuTrigger asChild>
            <Button ref={opener} type="button" size="icon-sm" variant="ghost" aria-label={ui("채팅 더 보기")} title={ui("채팅 더 보기")}>
              <Ellipsis aria-hidden="true" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" onCloseAutoFocus={(event) => { if (open) event.preventDefault(); }}>
            <DropdownMenuItem onSelect={() => setOpen(true)}><Settings aria-hidden="true" /> {t("title")}</DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      ) : trigger}
      {open && <ChatDetailPanel pane="displaySettings" title={t("title")} closeLabel={t("close")} panelId={panelId}
        invoker={opener.current} onClose={() => setOpen(false)}>
          <div className="min-h-0 min-w-0 flex-1 overflow-y-auto overscroll-contain p-4">
            <AppearanceSettings />
          </div>
      </ChatDetailPanel>}
    </>
  );
}
