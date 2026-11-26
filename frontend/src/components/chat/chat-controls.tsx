"use client";

import type { RuntimeInfo } from "@/components/workbench/shared";

export type Effort = "low" | "medium" | "high";

interface Props {
  engines: RuntimeInfo[];
  engine: string;
  effort: Effort;
  onEngineChange: (engine: string) => void;
  onEffortChange: (effort: Effort) => void;
  disabled: boolean;
}

export function ChatControls({
  engines,
  engine,
  effort,
  disabled,
  onEngineChange,
  onEffortChange,
}: Props) {
  return (
    <div className="flex flex-wrap items-center gap-3 text-sm">
      <label className="inline-flex items-center gap-1.5">
        실행기
        <select
          className="bg-card border-input min-h-control max-w-full rounded-md border px-2"
          value={engine}
          disabled={disabled || !engines.length}
          onChange={(e) => onEngineChange(e.target.value)}
        >
          {!engine && (
            <option value="">{engines.length ? "실행기 선택" : "설치·로그인 필요"}</option>
          )}
          {engines.map((item) => (
            <option key={item.id} value={item.id}>
              {item.label}
              {item.model && " · " + item.model}
            </option>
          ))}
        </select>
      </label>
      <label className="inline-flex items-center gap-1.5">
        노력 수준
        <select
          className="bg-card border-input min-h-control rounded-md border px-2"
          value={effort}
          disabled={disabled}
          onChange={(e) => onEffortChange(e.target.value as Effort)}
        >
          <option value="low">낮음</option>
          <option value="medium">보통</option>
          <option value="high">높음</option>
        </select>
      </label>
    </div>
  );
}
