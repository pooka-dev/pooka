"use client";

import { useState, type MouseEvent } from "react";

import { Button } from "@/components/ui/button";
import type { AttentionItem } from "@/components/workbench/attention";
import { useWorkspaceLanguage, useWorkspaceText } from "@/lib/workspace-copy";
import type { DocumentRun, Scalar } from "@/types/document-work";
import { StatusWidget, type StatusTone } from "./status-widget";

type Open = (event: MouseEvent<HTMLButtonElement>) => void;
const PENDING = new Set<DocumentRun["status"]>(["DRAFT_READY", "REVIEW_REQUIRED"]);
export const WORKING_RUN = new Set<DocumentRun["status"]>(["EXECUTING"]);

const shown = (value: Scalar | undefined) => (value === null || value === undefined || value === "" ? "—" : String(value));

/**
 * First proposed cell as `Sheet1!B4 · 12/15 → 12/18`, the same pair the review starts on.
 * `target_ref` is the run's opaque reference for the runner, so the address comes from the target.
 */
export function representativeCell(run: DocumentRun) {
  const change = run.changes[0];
  const target = change && run.targets.find((item) => item.target_ref === change.target_ref);
  if (!change || !target) return null;
  return `${target.sheet}!${target.cell} · ${shown(target.expected_value)} → ${shown(change.value)}`;
}

/**
 * State of the room's latest document work. A waiting proposal missing from an attention list read
 * after the proposal appeared was made against an older approved version, so it cannot be approved.
 */
export function documentState(
  latest: DocumentRun | undefined, approved: DocumentRun | undefined, pending: ReadonlySet<string>, fresh: boolean,
) {
  if (latest?.status === "READY") return { run: latest, kind: "evidence" as const };
  if (latest && WORKING_RUN.has(latest.status)) return { run: latest, kind: "working" as const };
  if (latest && PENDING.has(latest.status)) {
    const kind = pending.has(latest.id) ? "review" : fresh ? "stale" : "checking";
    return { run: latest, kind: kind as "review" | "stale" | "checking" };
  }
  if (latest?.status === "FAILED") return { run: latest, kind: "failed" as const };
  if (approved) return { run: approved, kind: "approved" as const };
  return null;
}

const documentCopy = {
  evidence: { title: "근거 선택 대기", tone: "neutral", action: "문서 작업 열기" },
  working: { title: "변경안 만드는 중", tone: "progress", action: "문서 작업 열기" },
  review: { title: "셀 {0}개 검토 필요", tone: "attention", action: "변경안 검토" },
  stale: { title: "기준 버전이 바뀌었습니다", tone: "attention", action: "문서 작업 열기" },
  checking: { title: "변경안 상태 확인 중", tone: "progress", action: "문서 작업 열기" },
  failed: { title: "변경안을 만들지 못했습니다", tone: "danger", action: "문서 작업 열기" },
  approved: { title: "확정 완료", tone: "success", action: "확정본 열기" },
} satisfies Record<string, { title: string; tone: StatusTone; action: string }>;

const attentionCopy: Record<Exclude<AttentionItem["kind"], "document">, { title: string; action: string }> = {
  login: { title: "로그인 필요", action: "예약 회차 열기" },
  captcha: { title: "CAPTCHA 확인 필요", action: "예약 회차 열기" },
  consent: { title: "외부 전송 확인 필요", action: "보낼 내용 확인" },
  notice: { title: "새 공지 확인 필요", action: "공지 확인" },
};

/** Status cards for this room's document work and waiting checks, after the latest message. */
export function RoomWorkWidgets({ latest, approved, attention, attentionFresh, onDocument, onAttention }: {
  latest: DocumentRun | undefined;
  approved: DocumentRun | undefined;
  attention: AttentionItem[];
  /** The attention list was read after the latest run reached its current status. */
  attentionFresh: boolean;
  onDocument: (runId: string, invoker: HTMLButtonElement) => void;
  onAttention: (item: AttentionItem, invoker: HTMLButtonElement, stay: (message?: string) => void) => void;
}) {
  const ui = useWorkspaceText();
  const locale = useWorkspaceLanguage();
  const [errors, setErrors] = useState<Record<string, string>>({});
  const pending = new Set(attention.filter((item) => item.kind === "document").map((item) => item.run_id));
  const document = documentState(latest, approved, pending, attentionFresh);
  const clock = new Intl.DateTimeFormat(locale, { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
  const when = (value: string) => <time dateTime={value}>{clock.format(new Date(value))}</time>;
  const stay = (key: string) => (message?: string) => setErrors((current) => ({ ...current, [key]: message ?? "" }));

  const checks = attention.filter((item): item is AttentionItem & { kind: keyof typeof attentionCopy } =>
    item.kind !== "document");

  return (
    <div className="space-y-2" data-room-work-widgets>
      {document && (() => {
        const { run, kind } = document;
        const copy = documentCopy[kind];
        const open: Open = (event) => onDocument(run.id, event.currentTarget);
        return (
          <StatusWidget kind="document" tone={copy.tone}
            title={ui(copy.title, [run.changes.length])}
            meta={kind === "evidence" || kind === "working" || kind === "review"
              ? <><span>{ui("문서 작업")}</span><span aria-hidden="true">·</span>{when(run.created_at)}</>
              : ui("문서 작업")}
            detail={kind === "approved"
              ? ui("{0} · 확정본 {1}", [run.workbook_filename, run.id.slice(0, 8)])
              : kind === "stale"
                ? ui("{0} · 최신 확정본에서 변경안을 다시 만드세요.", [run.workbook_filename])
                : ui("{0} · 근거 {1}", [run.workbook_filename, run.source_filename])}
            code={(kind === "review" || kind === "approved") ? representativeCell(run) : undefined}
            action={<Button type="button" size="compact" variant={kind === "review" ? "secondary" : "outline"}
              onClick={open}>{ui(copy.action)}</Button>} />
        );
      })()}
      {checks.map((item) => {
        const copy = attentionCopy[item.kind];
        const key = item.kind + item.run_id;
        return (
          <StatusWidget key={key} kind={"attention-" + item.kind} tone="attention" title={ui(copy.title)}
            meta={<><span>{ui("예약")}</span><span aria-hidden="true">·</span>{when(item.occurred_at)}</>}
            detail={errors[key] ? <span role="alert" className="text-status-danger">{ui(errors[key])}</span> : item.title}
            action={<Button type="button" size="compact" variant="secondary"
              onClick={(event) => onAttention(item, event.currentTarget, stay(key))}>{ui(copy.action)}</Button>} />
        );
      })}
    </div>
  );
}
