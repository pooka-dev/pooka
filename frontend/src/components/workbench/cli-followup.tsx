"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import {
  CLI_TEXT_LIMIT,
  FULL_DRAFT_LIMIT,
  InputPlanReview,
  planCliFollowup,
  selectedInput,
  type InputPlan,
} from "./cli-input-plan";
import {
  isScheduleComposerCandidate,
  ordinaryScheduleNotice,
  useScheduleFallback,
} from "./schedule-proposal";

export function CliFollowup({
  endpoint,
  engineLabel,
  onSchedule,
  disabled,
  finished,
  onMoveDraft,
}: {
  endpoint: string;
  engineLabel: string;
  onSchedule: (text: string, clearConfirmedInput: () => void) => Promise<boolean>;
  disabled: boolean;
  finished: boolean;
  onMoveDraft: (text: string) => void;
}) {
  const ui = useWorkspaceText();
  const [text, setText] = useState("");
  const [waiting, setWaiting] = useState(false);
  const [receipt, setReceipt] = useState("");
  const [plan, setPlan] = useState<InputPlan | null>(null);
  const [error, setError] = useState("");
  const attempt = useRef<string | null>(null);
  const sending = useRef(false);
  const fallback = useScheduleFallback(text);
  const schedule = isScheduleComposerCandidate(text) && !fallback.ordinary;

  async function send(fragment?: number, explicitMessage?: string) {
    if (disabled || sending.current || !text.trim()) return;
    const draft = text;
    if (explicitMessage !== undefined && explicitMessage !== draft) return;
    const length = Array.from(draft).length;
    if (length > FULL_DRAFT_LIMIT) {
      setError("추가 입력은 최대 32,000자까지 검사할 수 있습니다.");
      return;
    }
    const chosen =
      fragment !== undefined && plan?.source === draft ? selectedInput(plan, fragment) : null;
    if (fragment !== undefined && !chosen) return;
    sending.current = true;
    setWaiting(true);
    setError("");
    try {
      if (
        fragment === undefined &&
        explicitMessage === undefined &&
        isScheduleComposerCandidate(draft)
      ) {
        const onOrdinary = fallback.onOrdinary();
        const intercepted = await onSchedule(draft, () => {
          setText((current) => (current === draft ? "" : current));
        });
        if (!intercepted) onOrdinary();
        return;
      }
      if (fragment === undefined && length > CLI_TEXT_LIMIT) {
        setPlan(await planCliFollowup(endpoint, draft));
        return;
      }
      attempt.current ??= crypto.randomUUID();
      const response = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          text: chosen?.text ?? draft,
          attempt: attempt.current,
          ...(chosen && plan ? { selection: { id: plan.id, fragment } } : {}),
        }),
      });
      const result = await response.json();
      if (!response.ok || result.queued !== true || typeof result.preview !== "string") {
        throw new Error(
          typeof result.detail === "string" ? result.detail : ui("실행 중 입력을 전달하지 못했습니다."),
        );
      }
      setText(chosen?.remainder ?? "");
      setPlan(null);
      setReceipt(result.preview);
      attempt.current = null;
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : ui("추가 입력의 전달을 확인하지 못했습니다."),
      );
    } finally {
      sending.current = false;
      setWaiting(false);
    }
  }

  if (finished && !text.trim() && !receipt) return null;
  const review = !disabled && !waiting && plan?.source === text ? plan : null;

  return (
    <section
      aria-label={engineLabel + (" " + ui("실행 중 입력") + "")}
      className="rounded-dialog bg-card min-w-0 space-y-2 border px-3 py-2"
    >
      <label className="text-body grid gap-1">{ui("실행에 입력 덧붙이기")}
        <textarea
          rows={2}
          value={text}
          disabled={disabled || waiting}
          onChange={(event) => {
            setText(event.target.value);
            attempt.current = null;
            setPlan(null);
            setError("");
          }}
          className="border-input focus-visible:outline-ring w-full min-w-0 resize-y rounded-md border bg-transparent px-2 py-1.5 focus-visible:outline-2"
        />
      </label>
      {review && (
        <InputPlanReview
          key={review.id}
          plan={review}
          label={engineLabel}
          onConfirm={(index) => void send(index)}
          onClose={() => setPlan(null)}
        />
      )}
      <div className="flex flex-wrap items-center gap-2">
        {finished && text.trim() ? (
          <Button
            type="button"
            size="sm"
            onClick={() => {
              onMoveDraft(text);
              setText("");
            }}
          >{ui("남은 초안을 입력창으로 옮기기")}
          </Button>
        ) : !disabled && !review ? (
          <Button
            type="button"
            size="decision"
            disabled={disabled || waiting || !text.trim()}
            onClick={() => void send(undefined, fallback.ordinary ? text : undefined)}
          >
            {waiting
              ? ui("확인 중…")
              : fallback.ordinary
                ? ui("일반 추가 입력 보내기")
                : schedule
                  ? ui("예약 제안 보기")
                  : ui("추가 입력 보내기")}
          </Button>
        ) : null}
        {!finished && (
          <p className="text-meta text-muted-foreground">
            {schedule
              ? ui("POOKA에서 예약 요청을 확인합니다.")
              : ui("개인정보를 가린 뒤 현재 응답에 이어 전달합니다.")}
          </p>
        )}
      </div>
      {fallback.ordinary && (
        <p role="status" className="text-meta">
          {ordinaryScheduleNotice}
        </p>
      )}
      {receipt && (
        <details className="text-body">
          <summary>{ui("추가 입력을 받았습니다 · 가명 본문")}</summary>
          <p className="wrap-anywhere whitespace-pre-wrap">{receipt}</p>
        </details>
      )}
      {error && (
        <p role="alert" className="text-body text-status-danger">
          {ui(error)}
        </p>
      )}
    </section>
  );
}
