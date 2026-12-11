"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useState } from "react";
import { Check, ChevronDown, Search, Zap } from "lucide-react";
import type { RuntimeInfo } from "@/components/workbench/shared";
import { selectClass } from "@/components/workbench/shared";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import type { Effort } from "@/lib/cli-chat-preferences";
import { UsageGuidance } from "@/components/workbench/usage-guidance";
import { CliConnect } from "@/components/workbench/cli-connect";
import type { CliAccountEngine } from "@/api/cli-accounts";

const EFFORT_LABEL: Record<Effort, string> = {
  none: "없음", minimal: "최소", low: "낮음", medium: "보통", high: "높음",
  xhigh: "매우 높음", max: "최대", ultra: "울트라",
};
const LEGACY_EFFORTS: Effort[] = ["low", "medium", "high"];

interface Props {
  engines: RuntimeInfo[];
  connectable?: (RuntimeInfo & { id: CliAccountEngine })[];
  engine: string;
  engineLabel: string;
  effort: Effort;
  model?: string;
  defaultSelected?: boolean;
  fast: boolean;
  onFastChange: (fast: boolean) => void;
  onModelChange: (model: string) => void;
  onEngineChange: (engine: string) => void;
  onEffortChange: (effort: Effort) => void;
  disabled: boolean;
  extensionCount?: number;
  recent?: {
    turns: number;
    included: boolean;
    disabled: boolean;
    onChange: (included: boolean) => void;
  };
}

export function ChatControls({
  engines,
  connectable = [],
  engine,
  engineLabel,
  effort,
  model,
  defaultSelected = false,
  fast,
  onFastChange,
  onModelChange,
  disabled,
  extensionCount = 0,
  onEngineChange,
  onEffortChange,
  recent,
}: Props) {
  const ui = useWorkspaceText();
  const [search, setSearch] = useState("");
  const [expanded, setExpanded] = useState(false);
  const runner = engines.find((item) => item.id === engine);
  const catalog = runner?.models ?? [];
  const recommended = catalog.find((item) => item.id === runner?.model) ?? catalog.find((item) => item.default);
  const selected = catalog.find((item) => item.id === model);
  const efforts = catalog.length ? selected?.efforts ?? [] : LEGACY_EFFORTS;
  const query = search.trim().toLocaleLowerCase();
  const matches = query ? catalog.filter((item) =>
    [item.label, item.id, item.description].some((value) => value?.toLocaleLowerCase().includes(query)),
  ) : catalog;
  const visible = query || expanded ? matches : matches.slice(0, 5);
  const modelLabel = selected?.label.replace(/\s*\(recommended\)$/i, "") ?? model ?? runner?.model;
  const namedModel = modelLabel?.toLowerCase() === "default" ? undefined : modelLabel;
  const caption = engineLabel ? [engineLabel, defaultSelected ? (namedModel ? `Default (${namedModel})` : "Default") : modelLabel].filter(Boolean).join(" · ") : "";
  return (
    <Popover onOpenChange={(open) => {
      if (!open) { setSearch(""); setExpanded(false); }
    }}>
      <PopoverTrigger asChild>
        <Button
          type="button"
          size="compact"
          variant="ghost"
          className="max-w-full min-w-0 whitespace-normal text-left pointer-coarse:min-h-11"
          disabled={(disabled || !engines.length) && (!recent || recent.disabled)}
        >
          <span className="sr-only">{ui("실행기 설정")}</span>
          {caption
            ? [caption, ui(EFFORT_LABEL[effort]), recent?.included && ui("최근 대화 포함")].filter(Boolean).join(" · ")
            : ui("실행기 선택")}
          {fast && <Zap aria-label="Fast" />}
          <ChevronDown aria-hidden="true" />
        </Button>
      </PopoverTrigger>
      <PopoverContent
        side="top"
        align="start"
        aria-label={ui("실행기 설정")}
        className="grid max-h-[var(--radix-popover-content-available-height)] w-80 max-w-[var(--radix-popover-content-available-width)] gap-2 overflow-y-auto overscroll-contain p-2"
      >
        <label className="text-body grid min-w-0 gap-1">{ui("실행기")}
          <select
            className={selectClass}
            value={engine}
            disabled={disabled}
            onChange={(e) => {
              setSearch("");
              setExpanded(false);
              onEngineChange(e.target.value);
            }}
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
                {item.multi_tool !== false && extensionCount > 0
                  ? " · " + ui("확장 {0}개", [extensionCount])
                  : item.multi_tool === false
                    ? " · " +
                      ui("글자만") +
                      " · " +
                      (item.protocol === "unsupported"
                        ? ui("지원 안 함")
                        : ui("확장을 쓰려면 업데이트"))
                    : ""}
              </option>
            ))}
          </select>
        </label>
        {runner && (
          <p className="text-meta text-muted-foreground px-1">
            {runner.multi_tool !== false
              ? extensionCount > 0
                ? ui("확장 {0}개", [extensionCount])
                : null
              : `${ui("글자만")} · ${
                  runner.protocol === "unsupported"
                    ? ui("지원 안 함")
                    : ui("확장을 쓰려면 업데이트")
                }`}
          </p>
        )}
        {connectable.length > 0 && (
          <div role="group" aria-label={ui("다른 실행기 연결")} className="border-workspace-divider grid gap-1 border-b pb-2">
            {connectable.map((item) => (
              <div key={item.id} className="grid min-w-0 gap-0.5">
                <span className="text-body font-medium">{item.label}</span>
                <CliConnect runtime={item} className="text-meta" />
              </div>
            ))}
          </div>
        )}
        {catalog.length > 0 && <div className="border-workspace-divider grid gap-1 border-b pb-2">
          <label className="text-muted-foreground focus-within:ring-ring flex min-w-0 items-center gap-2 rounded-md px-2 focus-within:ring-1">
            <Search aria-hidden="true" className="size-4 shrink-0" />
            <input type="search" value={search} disabled={disabled}
              aria-label={ui("모델 검색")} placeholder={ui("모델 검색")}
              className="text-body text-foreground min-h-9 min-w-0 flex-1 outline-none"
              onChange={(event) => setSearch(event.target.value)} />
          </label>
          <div className="grid max-h-64 gap-0.5 overflow-y-auto overscroll-contain" aria-label={ui("모델")}>
            {model && !selected && <p className="text-meta text-muted-foreground p-2" role="status">{ui("{0} · 사용 불가", [model])}</p>}
            {recommended && (!query || "default".includes(query)) && (
              <button type="button" disabled={disabled} aria-pressed={defaultSelected} onClick={() => onModelChange("")}
                className="hover:bg-muted focus-visible:outline-ring aria-pressed:bg-muted flex min-h-10 items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left focus-visible:outline-2 focus-visible:-outline-offset-2">
                <span className="text-body min-w-0"><span className="block font-medium">Default</span>
                  <span className="text-meta text-muted-foreground block wrap-anywhere">{recommended.label.replace(/\s*\(recommended\)$/i, "")}</span></span>
                {defaultSelected && <Check aria-hidden="true" className="size-4 shrink-0" />}
              </button>
            )}
            {visible.map((item) => (
              <button type="button" key={item.id} disabled={disabled} aria-pressed={!defaultSelected && item.id === model}
                className="hover:bg-muted focus-visible:outline-ring aria-pressed:bg-muted grid min-h-10 min-w-0 grid-cols-[minmax(0,1fr)_auto] items-center gap-2 rounded-md px-2 py-1.5 text-left focus-visible:outline-2 focus-visible:-outline-offset-2"
                onClick={() => onModelChange(item.id)}>
                <span className="text-body min-w-0 wrap-anywhere">
                  <span className="block font-medium">{item.label}</span>
                  {item.description && <span className="text-meta text-muted-foreground block">{item.description}</span>}
                </span>
                {!defaultSelected && item.id === model && <Check aria-hidden="true" className="size-4" />}
              </button>
            ))}
            {!matches.length && !(recommended && "default".includes(query)) && <p className="text-meta text-muted-foreground px-2 py-1" role="status">{ui("일치하는 모델이 없습니다.")}</p>}
          </div>
          {!query && matches.length > 5 && <Button type="button" variant="ghost" size="sm" aria-expanded={expanded}
            onClick={() => setExpanded(!expanded)}>
            {expanded ? ui("모델 접기") : ui("모델 더 보기 ({0})", [matches.length - 5])}
          </Button>}
        </div>}
        <fieldset className="min-w-0" disabled={disabled || !runner}>
          <legend className="text-meta text-muted-foreground mb-1">{ui("노력 수준")}</legend>
          <div className="bg-muted flex flex-wrap items-center gap-0.5 rounded-md p-0.5">
            {efforts.map((value) => <Button key={value} type="button" size="compact" data-effort={value} variant={value === effort ? "outline" : "ghost"}
              aria-pressed={value === effort} onClick={() => onEffortChange(value)}>{ui(EFFORT_LABEL[value] ?? value)}</Button>)}
            {!efforts.includes(effort) && <span className="text-meta text-muted-foreground px-2">{ui("{0} · 사용 불가", [effort])}</span>}
          </div>
        </fieldset>
        {selected?.fast && (
          <Button type="button" size="sm" variant={fast ? "secondary" : "ghost"} disabled={disabled}
            aria-pressed={fast} title={ui("Codex의 빠른 처리 속도 · 사용량이 늘어날 수 있습니다.")}
            onClick={() => onFastChange(!fast)}>
            <Zap aria-hidden="true" /> Fast
          </Button>
        )}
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
