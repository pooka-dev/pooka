"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { ChevronDown } from "lucide-react";
import type { RuntimeInfo } from "@/components/workbench/shared";
import { selectClass } from "@/components/workbench/shared";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import type { Effort } from "@/lib/cli-chat-preferences";
import { UsageGuidance } from "@/components/workbench/usage-guidance";

const EFFORT_LABEL: Partial<Record<Effort, string>> = { low: "낮음", medium: "보통", high: "높음" };
const LEGACY_EFFORTS: Effort[] = ["low", "medium", "high"];

interface Props {
  engines: RuntimeInfo[];
  engine: string;
  engineLabel: string;
  effort: Effort;
  model?: string;
  onModelChange: (model: string) => void;
  onEngineChange: (engine: string) => void;
  onEffortChange: (effort: Effort) => void;
  disabled: boolean;
  recent?: {
    turns: number;
    included: boolean;
    disabled: boolean;
    onChange: (included: boolean) => void;
  };
}

export function ChatControls({
  engines,
  engine,
  engineLabel,
  effort,
  model,
  onModelChange,
  disabled,
  onEngineChange,
  onEffortChange,
  recent,
}: Props) {
  const ui = useWorkspaceText();
  const catalog = engines.find((item) => item.id === engine)?.models ?? [];
  const efforts = catalog.length
    ? catalog.find((item) => item.id === model)?.efforts ?? []
    : LEGACY_EFFORTS;
  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button
          type="button"
          size="compact"
          variant="ghost"
          className="max-w-full min-w-0 whitespace-normal text-left pointer-coarse:min-h-11"
          disabled={(disabled || !engines.length) && (!recent || recent.disabled)}
        >
          <span className="sr-only">{ui("실행기 설정")}</span>
          {engineLabel ? `${engineLabel} · ${ui(EFFORT_LABEL[effort] ?? effort)}` : ui("실행기 선택")}
          {recent?.included && <span className="text-muted-foreground">{ui("· 최근 대화 포함")}</span>}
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
                {item.version && " · " + item.version}
              </option>
            ))}
          </select>
        </label>
        {catalog.length > 0 && (
          <label className="text-body grid min-w-0 gap-1">{ui("모델")}
            <select className={selectClass} value={model ?? ""} disabled={disabled}
              onChange={(event) => onModelChange(event.target.value)}>
              {!catalog.some((item) => item.id === model) && (
                <option value={model ?? ""} disabled>{model ? ui("{0} · 사용 불가", [model]) : ui("모델")}</option>
              )}
              {catalog.map((item) => <option value={item.id} key={item.id}>{item.label}</option>)}
            </select>
          </label>
        )}
        <label className="text-body grid min-w-0 gap-1">{ui("노력 수준")}
          <select
            className={selectClass}
            value={effort}
            disabled={disabled || !engines.some((item) => item.id === engine) || !efforts.length}
            onChange={(e) => onEffortChange(e.target.value as Effort)}
          >
            {!efforts.includes(effort) && <option value={effort} disabled>{ui("{0} · 사용 불가", [effort])}</option>}
            {efforts.map((value) => (
              <option key={value} value={value}>{ui(EFFORT_LABEL[value] ?? value)}</option>
            ))}
          </select>
        </label>
        {recent && (
          <label className="text-body flex min-w-0 items-center gap-2 pointer-coarse:min-h-11">
            <input type="checkbox" className="accent-primary focus-visible:outline-ring size-4 shrink-0 focus-visible:outline-2 focus-visible:outline-offset-2"
              checked={recent.included} disabled={recent.disabled}
              onChange={(event) => recent.onChange(event.currentTarget.checked)} />
            {ui("최근 대화 최대 {0}턴 포함", [recent.turns])}
          </label>
        )}
        <UsageGuidance />
      </PopoverContent>
    </Popover>
  );
}
