"use client";

import { useState } from "react";
import { Check, ChevronDown, Shield } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import type { PermissionLevel } from "@/lib/cli-chat-preferences";
import { useWorkspaceText } from "@/lib/workspace-copy";

export const PERMISSION_LEVELS: readonly {
  level: PermissionLevel;
  name: string;
  desc: string;
}[] = [
  {
    level: 1,
    name: "읽기만",
    desc: "읽기만 합니다. 파일을 만들거나 외부로 보내지 않습니다",
  },
  {
    level: 2,
    name: "모두 묻기",
    desc: "로컬 도구도 매번 묻습니다",
  },
  {
    level: 3,
    name: "자동",
    desc: "로컬 도구는 자동, 외부 연결은 매번 묻습니다",
  },
  {
    level: 4,
    name: "신뢰한 연결 자동",
    desc: "신뢰로 표시한 연결은 묻지 않습니다 (가명 그대로 보냄)",
  },
  {
    level: 5,
    name: "모두 자동",
    desc: "모든 연결을 묻지 않습니다 (가명 그대로 보냄)",
  },
];

interface PermissionChipProps {
  level: PermissionLevel;
  defaultLevel: PermissionLevel;
  fallbackLevel?: PermissionLevel | null;
  disabled: boolean;
  onChange: (level: PermissionLevel) => void;
}

export function PermissionChip({
  level,
  defaultLevel,
  fallbackLevel,
  disabled,
  onChange,
}: PermissionChipProps) {
  const ui = useWorkspaceText();
  const [open, setOpen] = useState(false);
  const [confirmAutoAll, setConfirmAutoAll] = useState(false);
  const active = PERMISSION_LEVELS.find((item) => item.level === level) ?? PERMISSION_LEVELS[2]!;

  const handleSelect = (next: PermissionLevel) => {
    setOpen(false);
    if (next === level) return;
    if (next === 5) {
      setConfirmAutoAll(true);
      return;
    }
    onChange(next);
  };

  return (
    <>
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger asChild>
          <Button
            type="button"
            size="compact"
            variant="ghost"
            disabled={disabled}
            aria-label={ui("권한") + ": " + ui(active.name)}
            className="max-w-full min-w-0 pointer-coarse:min-h-11"
          >
            <Shield aria-hidden="true" className="size-3.5 shrink-0" />
            <span>{ui(active.name)}</span>
            {fallbackLevel && fallbackLevel !== level && (
              <span className="text-meta text-status-warning">
                · {ui("이 실행기에서는 {0}단계로 동작", [fallbackLevel])}
              </span>
            )}
            <ChevronDown aria-hidden="true" />
          </Button>
        </PopoverTrigger>
        <PopoverContent
          side="top"
          align="start"
          aria-label={ui("권한 · 이 대화")}
          className="grid w-80 max-w-[var(--radix-popover-content-available-width)] gap-1 p-2"
        >
          <p className="text-meta text-muted-foreground px-2 py-1 font-medium">
            {ui("권한 · 이 대화")}
          </p>
          <div role="radiogroup" aria-label={ui("권한 · 이 대화")} className="grid gap-0.5">
            {PERMISSION_LEVELS.map((item) => {
              const selected = item.level === level;
              return (
                <button
                  key={item.level}
                  type="button"
                  role="radio"
                  aria-checked={selected}
                  disabled={disabled}
                  onClick={() => handleSelect(item.level)}
                  className="hover:bg-muted focus-visible:outline-ring aria-checked:bg-muted grid min-h-10 grid-cols-[minmax(0,1fr)_auto] items-center gap-2 rounded-md px-2 py-1.5 text-left focus-visible:outline-2 focus-visible:-outline-offset-2"
                >
                  <span className="min-w-0">
                    <span className="text-body flex items-center gap-1.5 font-medium">
                      <span>{ui(item.name)}</span>
                      {item.level === defaultLevel && (
                        <span className="text-meta text-muted-foreground font-normal">
                          · {ui("기본")}
                        </span>
                      )}
                      {fallbackLevel && item.level > fallbackLevel && (
                        <span className="text-meta text-status-warning font-normal">
                          · {ui("이 실행기에서는 {0}단계로 동작", [fallbackLevel])}
                        </span>
                      )}
                    </span>
                    <span className="text-meta text-muted-foreground block wrap-anywhere">
                      {ui(item.desc)}
                    </span>
                  </span>
                  {selected && <Check aria-hidden="true" className="size-4 shrink-0" />}
                </button>
              );
            })}
          </div>
          <p className="border-workspace-divider text-meta text-muted-foreground mt-1 border-t px-2 pt-2 wrap-anywhere">
            {ui("실제 값을 되돌려 보내는 호출은 어느 수준에서도 묻습니다")}
          </p>
        </PopoverContent>
      </Popover>

      <ConfirmDialog
        open={confirmAutoAll}
        onOpenChange={setConfirmAutoAll}
        title={ui("모두 자동으로 바꿀까요?")}
        description={ui(
          "모든 연결이 묻지 않고 호출합니다. 가명은 그대로 보내고, 실제 값을 보내는 호출은 계속 묻습니다.",
        )}
        cancelLabel={ui("취소")}
        confirmLabel={ui("모두 자동")}
        onConfirm={() => {
          setConfirmAutoAll(false);
          onChange(5);
        }}
      />
    </>
  );
}
