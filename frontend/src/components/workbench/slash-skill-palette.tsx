"use client";

import { useMemo } from "react";
import { Sparkles, Terminal, X } from "lucide-react";
import type { SkillItem } from "@/api/skills";
import { Button } from "@/components/ui/button";
import { useWorkspaceText } from "@/lib/workspace-copy";

export interface SlashCommandEntry {
  id: string;
  name: string;
  description: string;
  template: string;
}

export interface SelectedSkillChip {
  id: string;
  name: string;
}

interface SlashSkillPaletteProps {
  query: string | null;
  skills: SkillItem[];
  commands?: SlashCommandEntry[];
  supportsSkills: boolean;
  activeIndex: number;
  onSelectSkill: (skill: SkillItem) => void;
  onSelectCommand?: (cmd: SlashCommandEntry) => void;
}

export function extractSlashQuery(text: string): string | null {
  const match = /(?:^|\s)\/([^\s/]*)$/.exec(text);
  return match ? match[1] ?? "" : null;
}

export function stripTrailingSlashToken(text: string): string {
  return text.replace(/(?:^|\s)\/[^\s/]*$/, (m) => (m.startsWith(" ") ? " " : ""));
}

export function SlashSkillPalette({
  query,
  skills,
  commands = [],
  supportsSkills,
  activeIndex,
  onSelectSkill,
  onSelectCommand,
}: SlashSkillPaletteProps) {
  const ui = useWorkspaceText();
  const normalized = (query ?? "").trim().toLowerCase();

  const matchedSkills = useMemo(() => {
    if (!supportsSkills) return [];
    return skills.filter(
      (s) =>
        s.enabled &&
        (!normalized ||
          s.id.toLowerCase().includes(normalized) ||
          s.name.toLowerCase().includes(normalized) ||
          s.description.toLowerCase().includes(normalized)),
    );
  }, [skills, supportsSkills, normalized]);

  const matchedCommands = useMemo(() => {
    return commands.filter(
      (c) =>
        !normalized ||
        c.name.toLowerCase().includes(normalized) ||
        c.description.toLowerCase().includes(normalized),
    );
  }, [commands, normalized]);

  if (query === null) return null;

  const total = matchedSkills.length + matchedCommands.length;

  return (
    <div
      role="listbox"
      aria-label={ui("스킬")}
      className="border-workspace-divider bg-popover text-popover-foreground rounded-card max-h-60 overflow-y-auto border p-1.5 shadow-md"
    >
      {total === 0 ? (
        <p role="status" className="text-meta text-muted-foreground px-2 py-2">
          {ui("일치하는 스킬이나 명령이 없습니다")}
        </p>
      ) : (
        <div className="grid gap-1">
          {matchedSkills.length > 0 && (
            <div>
              <p className="text-meta text-muted-foreground px-2 py-1 font-medium">
                {ui("스킬")}
              </p>
              {matchedSkills.map((skill, idx) => (
                <button
                  key={skill.id}
                  type="button"
                  role="option"
                  aria-selected={idx === activeIndex}
                  onMouseDown={(e) => {
                    e.preventDefault();
                    onSelectSkill(skill);
                  }}
                  className={`hover:bg-muted flex w-full items-start gap-2 rounded-md px-2 py-1.5 text-left ${
                    idx === activeIndex ? "bg-muted" : ""
                  }`}
                >
                  <Sparkles aria-hidden="true" className="mt-0.5 size-3.5 shrink-0" />
                  <span className="min-w-0 flex-1">
                    <span className="text-body block font-medium">/{skill.id}</span>
                    {skill.description && (
                      <span className="text-meta text-muted-foreground block truncate">
                        {skill.description}
                      </span>
                    )}
                  </span>
                </button>
              ))}
            </div>
          )}
          {matchedCommands.length > 0 && (
            <div>
              <p className="text-meta text-muted-foreground px-2 py-1 font-medium">
                {ui("명령")}
              </p>
              {matchedCommands.map((cmd, idx) => {
                const flatIndex = matchedSkills.length + idx;
                return (
                  <button
                    key={cmd.id}
                    type="button"
                    role="option"
                    aria-selected={flatIndex === activeIndex}
                    onMouseDown={(e) => {
                      e.preventDefault();
                      onSelectCommand?.(cmd);
                    }}
                    className={`hover:bg-muted flex w-full items-start gap-2 rounded-md px-2 py-1.5 text-left ${
                      flatIndex === activeIndex ? "bg-muted" : ""
                    }`}
                  >
                    <Terminal aria-hidden="true" className="mt-0.5 size-3.5 shrink-0" />
                    <span className="min-w-0 flex-1">
                      <span className="text-body block font-medium">/{cmd.name}</span>
                      {cmd.description && (
                        <span className="text-meta text-muted-foreground block truncate">
                          {cmd.description}
                        </span>
                      )}
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

interface SkillChipBarProps {
  chips: SelectedSkillChip[];
  enabledSkillIds: ReadonlySet<string>;
  supportsSkills: boolean;
  onRemove: (id: string) => void;
}

export function SkillChipBar({
  chips,
  enabledSkillIds,
  supportsSkills,
  onRemove,
}: SkillChipBarProps) {
  const ui = useWorkspaceText();
  if (!chips.length) return null;

  return (
    <div className="flex flex-wrap items-center gap-1.5 px-1 pt-0.5" role="group" aria-label={ui("스킬")}>
      {chips.map((chip) => {
        const unavailable = !supportsSkills || !enabledSkillIds.has(chip.id);
        const reason = !supportsSkills
          ? ui("이 실행기에서는 스킬을 쓸 수 없습니다")
          : ui("연동 해제되었거나 삭제된 스킬입니다");
        return (
          <span
            key={chip.id}
            title={unavailable ? reason : undefined}
            className={`text-meta inline-flex items-center gap-1 rounded-full border px-2 py-0.5 ${
              unavailable
                ? "border-status-warning/50 bg-status-warning/10 text-status-warning"
                : "border-workspace-divider bg-muted text-foreground"
            }`}
          >
            <Sparkles aria-hidden="true" className="size-3 shrink-0" />
            <span>/{chip.id}</span>
            {unavailable && <span className="sr-only">({reason})</span>}
            <Button
              type="button"
              size="icon-sm"
              variant="ghost"
              className="size-4 p-0"
              aria-label={`${chip.name} ${ui("지우기")}`}
              onClick={() => onRemove(chip.id)}
            >
              <X aria-hidden="true" className="size-3" />
            </Button>
          </span>
        );
      })}
      {chips.some((c) => !supportsSkills || !enabledSkillIds.has(c.id)) && (
        <span role="status" className="text-meta text-status-warning">
          {!supportsSkills
            ? ui("이 실행기에서는 스킬을 쓸 수 없습니다")
            : ui("연동 해제되었거나 삭제된 스킬입니다")}
        </span>
      )}
    </div>
  );
}
