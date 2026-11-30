"use client";

import { useRef, useState } from "react";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { CLI_TEXT_LIMIT, FULL_DRAFT_LIMIT, planCliFollowup, selectedInput, type InputPlan } from "./cli-input-plan";
import { isScheduleComposerCandidate } from "./schedule-proposal";

export function useCliFollowup({
  endpoint, enabled, getText, setText, onSchedule, onQueued,
}: {
  endpoint?: string;
  enabled: boolean;
  getText: () => string;
  setText: (text: string) => void;
  onSchedule: (text: string, clearConfirmedInput: () => void) => Promise<boolean>;
  onQueued?: (id: string, original: string, masked: string) => void;
}) {
  const ui = useWorkspaceText();
  const [waiting, setWaiting] = useState(false);
  const [receipt, setReceipt] = useState<{ endpoint: string; preview: string }>();
  const [plan, setPlan] = useState<{ endpoint: string; input: InputPlan }>();
  const [error, setError] = useState<{ endpoint: string; message: string }>();
  const attempt = useRef<{ endpoint: string; draft: string; selection: string; id: string } | null>(null);
  const sending = useRef(false);
  const review = enabled && !waiting && plan?.endpoint === endpoint &&
    plan?.input.source === getText() ? plan.input : null;

  async function send(onOrdinary: () => void, explicitMessage?: string, fragment?: number) {
    const draft = getText();
    if (!endpoint || !enabled || sending.current || !draft.trim()) return;
    if (explicitMessage !== undefined && explicitMessage !== draft) return;
    const length = Array.from(draft).length;
    if (length > FULL_DRAFT_LIMIT) {
      setError({ endpoint, message: "추가 입력은 최대 32,000자까지 검사할 수 있습니다." });
      return;
    }
    const selection = fragment !== undefined && review ? { id: review.id, fragment } : undefined;
    const chosen = selection && review ? selectedInput(review, selection.fragment) : null;
    if (fragment !== undefined && !chosen) return;

    sending.current = true;
    setWaiting(true);
    setError(undefined);
    try {
      if (!selection && explicitMessage === undefined && isScheduleComposerCandidate(draft)) {
        const intercepted = await onSchedule(draft, () => {
          if (getText() === draft) setText("");
        });
        if (!intercepted) onOrdinary();
        return;
      }
      if (!selection && length > CLI_TEXT_LIMIT) {
        const input = await planCliFollowup(endpoint, draft);
        if (getText() === draft) setPlan({ endpoint, input });
        return;
      }
      const selectionKey = selection ? `${selection.id}:${selection.fragment}` : "";
      if (attempt.current?.endpoint !== endpoint || attempt.current.draft !== draft ||
          attempt.current.selection !== selectionKey) {
        attempt.current = { endpoint, draft, selection: selectionKey, id: crypto.randomUUID() };
      }
      const id = attempt.current.id;
      const original = chosen?.text ?? draft;
      const response = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: original, attempt: id, selection }),
      });
      const result = await response.json();
      if (!response.ok || result.queued !== true || typeof result.preview !== "string") {
        throw new Error(
          typeof result.detail === "string" ? result.detail : ui("실행 중 입력을 전달하지 못했습니다."),
        );
      }
      const current = getText();
      if (current.startsWith(draft)) setText((chosen?.remainder ?? "") + current.slice(draft.length));
      setPlan(undefined);
      setReceipt({ endpoint, preview: result.preview });
      onQueued?.(id, original, result.preview);
      attempt.current = null;
    } catch (reason) {
      setError({
        endpoint,
        message: reason instanceof Error ? reason.message : ui("추가 입력의 전달을 확인하지 못했습니다."),
      });
    } finally {
      sending.current = false;
      setWaiting(false);
    }
  }

  return {
    waiting,
    review,
    send,
    closeReview: () => setPlan(undefined),
    error: error?.endpoint === endpoint ? error?.message : undefined,
    receipt: receipt?.endpoint === endpoint ? receipt?.preview : undefined,
  };
}
