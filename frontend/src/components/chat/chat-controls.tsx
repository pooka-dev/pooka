"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { ChevronDown } from "lucide-react";
import type { RuntimeInfo } from "@/components/workbench/shared";
import { selectClass } from "@/components/workbench/shared";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import type { Effort } from "@/lib/cli-chat-preferences";
import { UsageGuidance } from "@/components/workbench/usage-guidance";

const EFFORT_LABEL: Record<Effort, string> = { low: "낮음", medium: "보통", high: "높음" };

interface Props {
  engines: RuntimeInfo[];
  engine: string;
  engineLabel: string;
  effort: Effort;
  onEngineChange: (engine: string) => void;
  onEffortChange: (effort: Effort) => void;
  disabled: boolean;
}

export function ChatControls({
  engines,
  engine,
  engineLabel,
  effort,
  disabled,
  onEngineChange,
  onEffortChange,
}: Props) {
  const ui = useWorkspaceText();
  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button
          type="button"
          size="compact"
          variant="outline"
          disabled={disabled || !engines.length}
        >
          <span className="sr-only">{ui("실행기 설정")}</span>
          {engineLabel ? `${engineLabel} · ${ui(EFFORT_LABEL[effort])}` : ui("실행기 선택")}
          <ChevronDown aria-hidden="true" />
        </Button>
      </PopoverTrigger>
      <PopoverContent
        side="top"
        align="start"
        aria-label={ui("실행기 설정")}
        className="grid max-h-[var(--radix-popover-content-available-height)] max-w-[var(--radix-popover-content-available-width)] gap-3 overflow-y-auto"
      >
        <label className="text-body grid min-w-0 gap-1">{ui("실행기")}
          <select
            className={selectClass}
            value={engine}
            disabled={disabled}
            onChange={(e) => onEngineChange(e.target.value)}
          >
            {!engines.some((item) => item.id === engine) && (
              <option value={engine} disabled>
                {engineLabel ? ui("{0} · 사용 불가", [engineLabel]) : ui("실행기 선택")}
              </option>
            )}
            {engines.map((item) => (
              <option key={item.id} value={item.id}>
                {item.label}
                {item.model && " · " + item.model}
              </option>
            ))}
          </select>
        </label>
        <label className="text-body grid min-w-0 gap-1">{ui("노력 수준")}
          <select
            className={selectClass}
            value={effort}
            disabled={disabled || !engines.some((item) => item.id === engine)}
            onChange={(e) => onEffortChange(e.target.value as Effort)}
          >
            {Object.entries(EFFORT_LABEL).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <UsageGuidance />
      </PopoverContent>
    </Popover>
  );
}
