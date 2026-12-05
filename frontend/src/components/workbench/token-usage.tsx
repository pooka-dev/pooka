"use client";

import { createContext, useContext } from "react";
import type { ApiRunner } from "@/api/api-keys";
import type { TokenUsage } from "@/api/token-usage";
import { useTokenUsage } from "@/domain/runtime/use-token-usage";
import { useWorkspaceText, type WorkspaceText } from "@/lib/workspace-copy";
import { hintClass } from "./shared";

export interface ReplyUsage {
  /** Saved and live API runner replies by message id. CLI replies have no entry. */
  byId: ReadonlyMap<string, TokenUsage>;
  /**
   * The usage of the run that was just saved. The thread keeps the stream's message id unless
   * it collides with another, so the last message also takes this value.
   */
  latest?: TokenUsage;
}

export const ReplyUsageContext = createContext<ReplyUsage>({ byId: new Map() });

export function useReplyUsage(messageId: string, isLast: boolean) {
  const { byId, latest } = useContext(ReplyUsageContext);
  return byId.get(messageId) ?? (isLast ? latest : undefined);
}

function count(ui: WorkspaceText, value: number) {
  return value.toLocaleString(ui.locale === "en" ? "en-US" : "ko-KR");
}

/** The compact line under an API runner reply: input, output and cached tokens. */
export function ReplyTokenUsage({ usage }: { usage: TokenUsage }) {
  const ui = useWorkspaceText();
  const parts = [ui("입력 {0} · 출력 {1} 토큰", [count(ui, usage.input_tokens), count(ui, usage.output_tokens)])];
  if (usage.cache_read_tokens > 0) parts.push(ui("캐시 {0}", [count(ui, usage.cache_read_tokens)]));
  const detail = ui("{0} · 합계 {1} 토큰", [usage.model, count(ui, usage.total_tokens)]);
  return (
    <p className={`${hintClass} mt-1 tabular-nums`} title={detail} data-testid="reply-token-usage">
      {parts.join(" · ")}
      <span className="sr-only"> · {detail}</span>
    </p>
  );
}

/** Saved token totals of one API key runner, across the user's rooms or in the open room. */
export function TokenUsageSummary({ engine, room }: { engine: ApiRunner; room?: string | null }) {
  const ui = useWorkspaceText();
  const usage = useTokenUsage(room);
  if (usage.error) return <p className={hintClass}>{ui("토큰 사용량을 불러오지 못했습니다.")}</p>;
  const total = usage.data?.items?.find((item) => item.engine === engine);
  if (!total) return null;
  const parts = [
    ui("{0}회", [count(ui, total.turns)]),
    ui("입력 {0}", [count(ui, total.input_tokens)]),
    ui("출력 {0}", [count(ui, total.output_tokens)]),
    ui("합계 {0} 토큰", [count(ui, total.total_tokens)]),
  ];
  if (total.cache_read_tokens > 0) parts.push(ui("캐시 {0}", [count(ui, total.cache_read_tokens)]));
  return (
    <div className="space-y-1" data-testid={`token-usage-${engine}`}>
      <p className="tabular-nums">
        <span className="font-medium">{room ? ui("이 방의 토큰 사용량") : ui("저장된 대화의 토큰 사용량")}</span>
        {" · "}{parts.join(" · ")}
      </p>
      <p className={hintClass}>{ui("공급자가 보고한 토큰 수입니다. 요금은 공급자 콘솔에서 확인하세요.")}</p>
    </div>
  );
}
