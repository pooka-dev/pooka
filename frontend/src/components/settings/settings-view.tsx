"use client";

import { forwardRef, type ReactNode } from "react";
import {
  Bell, Cpu, FileText, Globe, HardDrive, Palette, Puzzle, Shield, ShieldCheck, Slash, UserCircle, X, type LucideIcon,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { SETTINGS_SECTIONS, type SettingsSection } from "@/lib/settings-sections";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { cn } from "@/lib/utils";

export const SETTINGS_SECTION_META: Record<SettingsSection, { label: string; Icon: LucideIcon }> = {
  runners: { label: "실행기", Icon: Cpu },
  extensions: { label: "확장", Icon: Puzzle },
  browser: { label: "브라우저", Icon: Globe },
  documents: { label: "문서 도구", Icon: FileText },
  masking: { label: "가명처리 확인", Icon: ShieldCheck },
  appearance: { label: "화면 표시", Icon: Palette },
  app: { label: "앱 정보와 저장 공간", Icon: HardDrive },
  profile: { label: "프로필", Icon: UserCircle },
  account: { label: "계정", Icon: Shield },
  "slash-commands": { label: "슬래시 명령", Icon: Slash },
  notifications: { label: "알림", Icon: Bell },
};

/**
 * The full-window settings layout: a title bar with close, the section list and the section.
 * Used both over the chat (settings layer) and on the `/settings/*` routes.
 */
export const SettingsView = forwardRef<HTMLHeadingElement, {
  section: SettingsSection;
  titleId: string;
  onSelect: (section: SettingsSection) => void;
  onClose: () => void;
  children: ReactNode;
}>(function SettingsView({ section, titleId, onSelect, onClose, children }, headingRef) {
  const ui = useWorkspaceText();
  const current = SETTINGS_SECTION_META[section];
  return (
    <div className="flex h-full min-h-0 min-w-0 flex-1 flex-col">
      <header data-workspace-toolbar="settings"
        className="workspace-toolbar border-workspace-divider flex shrink-0 items-center gap-2 border-b pr-3"
        style={{
          minBlockSize: "var(--native-titlebar-height, var(--spacing-bar))",
          paddingInlineStart: "max(0.75rem, var(--native-titlebar-leading, 0px))",
        }}>
        <h1 id={titleId} className="text-heading mr-auto font-semibold">{ui("설정")}</h1>
        <Button type="button" variant="ghost" size="icon-sm" aria-label={ui("설정 닫기")} title={ui("설정 닫기")}
          onClick={onClose}>
          <X aria-hidden="true" />
        </Button>
      </header>
      <div className="flex min-h-0 min-w-0 flex-1 flex-col md:flex-row">
        <nav aria-label={ui("설정 항목")}
          className="border-workspace-divider shrink-0 overflow-x-auto border-b p-2 md:w-56 md:overflow-y-auto md:border-r md:border-b-0">
          <ul className="flex gap-1 md:flex-col">
            {SETTINGS_SECTIONS.map((id) => {
              const { label, Icon } = SETTINGS_SECTION_META[id];
              const active = id === section;
              return (
                <li key={id} className="shrink-0">
                  <Button type="button" variant={active ? "secondary" : "ghost"}
                    className={cn("w-full justify-start", active ? "font-semibold" : "text-muted-foreground")}
                    aria-current={active ? "page" : undefined}
                    data-settings-section={id}
                    onClick={() => onSelect(id)}>
                    <Icon aria-hidden="true" />
                    {ui(label)}
                  </Button>
                </li>
              );
            })}
          </ul>
        </nav>
        <div className="min-h-0 min-w-0 flex-1 overflow-y-auto overscroll-contain">
          <div className="mx-auto w-full max-w-[48rem] space-y-4 px-3 py-4 sm:px-6 sm:py-6">
            <h2 ref={headingRef} tabIndex={-1} className="text-title text-balance outline-none">
              {ui(current.label)}
            </h2>
            {children}
          </div>
        </div>
      </div>
    </div>
  );
});
