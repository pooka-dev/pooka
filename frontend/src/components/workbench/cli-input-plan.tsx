"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import type { CliChatPreference } from "@/lib/cli-chat-preferences";
import { VeilInputSwitch, type VeilInputView } from "./veil-input-switch";

export const CLI_TEXT_LIMIT = 12_000;
export const FULL_DRAFT_LIMIT = 32_000;

type Fragment = { start: number; end: number; preview: string };
export type InputDestination = CliChatPreference & {
  recentLimit: number;
  fast?: boolean;
  allowScheduleText?: boolean;
};
export type InputPlan = {
  source: string;
  id: string;
  length: number;
  fragments: Fragment[];
};

export type InitialInputPlan = InputPlan & InputDestination;

export function cliDestination(pick: InputDestination) {
  return {
    engine: pick.engine,
    effort: pick.effort,
    ...(pick.model ? { model: pick.model } : {}),
    ...(pick.fast ? { fast: true } : {}),
    include_recent: pick.recentLimit > 0,
    ...(pick.recentLimit ? { recent_limit: pick.recentLimit } : {}),
    ...(pick.allowScheduleText ? { allow_schedule_text: true } : {}),
  };
}

async function requestPlan(url: string, source: string, options?: object): Promise<InputPlan> {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...options, text: source }),
  });
  if (!response.ok) {
    const failure = await response.json().catch(() => null);
    throw new Error(
      typeof failure?.detail === "string"
        ? failure.detail
        : "입력을 안전하게 나누지 못했습니다. 초안을 줄인 뒤 다시 확인하세요.",
    );
  }
  return { ...(await response.json()), source } as InputPlan;
}

export async function planCliInput(room: string, source: string, destination: InputDestination) {
  const url = "/api/workbench/runtime/rooms/" + encodeURIComponent(room) + "/cli-input-plan";
  const plan = await requestPlan(url, source, cliDestination(destination));
  return { ...plan, ...destination };
}

export function planCliFollowup(endpoint: string, source: string, allowScheduleText?: boolean) {
  return requestPlan(
    endpoint + "-plan",
    source,
    allowScheduleText ? { allow_schedule_text: true } : undefined,
  );
}

export function selectedInput(plan: InputPlan, index: number) {
  const points = Array.from(plan.source);
  const fragment = plan.fragments[index];
  if (!fragment) return null;
  const { start, end } = fragment;
  return {
    text: points.slice(start, end).join(""),
    remainder: [points.slice(0, start).join(""), points.slice(end).join("")]
      .filter(Boolean)
      .join("\n"),
  };
}

export function InputPlanReview({
  plan,
  label,
  onConfirm,
  onClose,
}: {
  plan: InputPlan;
  label: string;
  onConfirm: (index: number) => void;
  onClose: () => void;
}) {
  const ui = useWorkspaceText();
  const [index, setIndex] = useState(0);
  const [view, setView] = useState<VeilInputView>("masked");
  const fragment = plan.fragments[index];
  if (!fragment) return null;
  return (
    <fieldset className="bg-muted/40 min-w-0 space-y-2 rounded-md border px-3 py-2">
      <legend className="text-body px-1 font-medium">{ui("보낼 범위 확인")}</legend>
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-meta text-muted-foreground">{ui("전체 {0}자 · 한 범위씩 보냅니다", [plan.length.toLocaleString(ui.locale)])}
        </p>
        {plan.fragments.map(({ start, end }, part) => (
          <Button
            key={start}
            type="button"
            size="sm"
            variant={part === index ? "secondary" : "outline"}
            aria-pressed={part === index}
            onClick={() => {
              setIndex(part);
              setView("masked");
            }}
          >
            {ui("{0}~{1}자", [(start + 1).toLocaleString(ui.locale), end.toLocaleString(ui.locale)])}
          </Button>
        ))}
      </div>
      <div className="flex justify-end">
        <VeilInputSwitch view={view} onChange={setView} />
      </div>
      <pre
        key={view}
        role="region"
        // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- Allow keyboard scrolling.
        tabIndex={0}
        aria-label={ui(view === "masked" ? "선택 범위의 가명 미리보기" : "원문")}
        className="text-body focus-visible:outline-ring max-h-28 overflow-auto font-sans wrap-anywhere whitespace-pre-wrap focus-visible:outline-2"
      >
        {view === "masked" ? fragment.preview : selectedInput(plan, index)?.text}
      </pre>
      <div className="flex flex-wrap gap-2">
        <Button type="button" size="decision" onClick={() => onConfirm(index)}>{ui("이 범위를 {0}로 보내기", [label])}
        </Button>
        <Button type="button" size="decision" variant="outline" onClick={onClose}>{ui("초안으로 돌아가기")}
        </Button>
      </div>
    </fieldset>
  );
}
