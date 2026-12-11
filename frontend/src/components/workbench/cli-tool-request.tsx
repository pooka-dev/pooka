"use client";

import { useEffect, useMemo, useState } from "react";
import { ChevronDown, ChevronRight, RotateCcw, ShieldAlert, Wrench } from "lucide-react";
import { sendToolDecision } from "@/api/extensions";
import { restoreWorkspaceBackup } from "@/api/workspaces";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { WorkbenchStatus } from "@/components/workbench/shared";
import type { CliToolActivityData, CliToolRequestData } from "@/lib/cli-agui";
import { useWorkspaceText } from "@/lib/workspace-copy";

interface CliToolRequestProps {
  request: CliToolRequestData;
  runner: string;
  room: string;
  run: string;
  disabled: boolean;
  onDecided: () => void;
}

export function CliToolRequest({
  request,
  runner,
  room,
  run,
  disabled,
  onDecided,
}: CliToolRequestProps) {
  const ui = useWorkspaceText();
  const [remaining, setRemaining] = useState(request.seconds);
  const [expanded, setExpanded] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setRemaining(request.seconds);
    const id = window.setInterval(() => {
      setRemaining((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => window.clearInterval(id);
  }, [request.id, request.seconds]);

  const isLocal = request.kind === "local_read" || request.kind === "local_write";
  const formattedArgs = useMemo(() => {
    try {
      return JSON.stringify(request.arguments, null, 2);
    } catch {
      return "{}";
    }
  }, [request.arguments]);

  const previewLines = formattedArgs.split("\n");
  const isLong = previewLines.length > 5 || formattedArgs.length > 260;
  const shownArgs = expanded || !isLong ? formattedArgs : previewLines.slice(0, 5).join("\n") + "\n…";

  async function decide(allow: boolean, trustConnector = false) {
    if (submitting || disabled) return;
    setSubmitting(true);
    setError(null);
    try {
      await sendToolDecision(room, run, {
        request: request.id,
        allow,
        trust_connector: trustConnector,
      });
      onDecided();
    } catch (err) {
      setError(err instanceof Error ? ui(err.message) : ui("승인 응답을 보내지 못했습니다."));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section
      aria-label={ui("도구 실행 승인")}
      className="border-workspace-divider bg-card rounded-card grid gap-2 border p-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          <ShieldAlert aria-hidden="true" className="text-status-warning size-4 shrink-0" />
          <p className="text-body font-medium wrap-anywhere">
            {isLocal
              ? ui('{0}가 로컬 도구 "{1}"를 쓰려 합니다', [runner, request.tool])
              : ui('{0}가 "{1}" 연결을 쓰려 합니다', [runner, request.connector_name])}
          </p>
        </div>
        <div className="flex items-center gap-1.5">
          {request.queue_total > 1 && (
            <WorkbenchStatus tone="neutral">
              {ui("요청 {0}/{1}", [request.queue_index, request.queue_total])}
            </WorkbenchStatus>
          )}
          <WorkbenchStatus tone="neutral">
            {isLocal
              ? request.tool
              : request.remote_host
                ? ui("원격 · {0}", [request.remote_host])
                : request.source_detail
                  ? ui("기기 안 연결 · {0}", [request.source_detail])
                  : ui("기기 안 연결")}
          </WorkbenchStatus>
        </div>
      </div>

      <div
        className={
          request.real_value_count > 0
            ? "border-status-warning/40 bg-status-warning/5 rounded-md border p-2"
            : "bg-muted/60 rounded-md p-2"
        }
      >
        <div className="flex items-center justify-between gap-2 pb-1">
          <span className="text-meta text-muted-foreground font-medium">
            {ui("보낼 내용")} ({request.tool})
            {request.real_value_count > 0 && (
              <span className="text-status-warning ml-1.5">
                · {ui("실제 값 {0}개 포함", [request.real_value_count])}
              </span>
            )}
          </span>
          {isLong && (
            <Button
              type="button"
              size="compact"
              variant="ghost"
              onClick={() => setExpanded((prev) => !prev)}
            >
              {expanded ? ui("접기") : ui("전체 보기")}
            </Button>
          )}
        </div>
        <pre className="text-meta overflow-x-auto whitespace-pre-wrap break-all font-mono">
          {shownArgs}
        </pre>
      </div>

      <p className="text-meta text-muted-foreground wrap-anywhere">
        {isLocal
          ? ui("{0}초 안에 답하지 않으면 실행하지 않습니다.", [remaining])
          : request.real_value_count > 0
            ? ui("실제 값 {0}개가 들어갑니다. {1}초 안에 답하지 않으면 보내지 않습니다.", [
                request.real_value_count,
                remaining,
              ])
            : ui("실제 값 없음. {0}초 안에 답하지 않으면 보내지 않습니다.", [remaining])}
      </p>

      {error && (
        <p role="alert" className="text-meta text-status-danger">
          {error}
        </p>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <Button
          type="button"
          size="decision"
          disabled={disabled || submitting}
          onClick={() => void decide(true)}
        >
          {ui("허용")}
        </Button>
        <Button
          type="button"
          size="decision"
          variant="outline"
          disabled={disabled || submitting}
          onClick={() => void decide(false)}
        >
          {ui("거부")}
        </Button>
        {request.can_trust && (
          <Button
            type="button"
            size="compact"
            variant="ghost"
            disabled={disabled || submitting}
            onClick={() => void decide(true, true)}
          >
            {ui("이 연결 신뢰")}
          </Button>
        )}
      </div>
    </section>
  );
}

interface CliToolActivityListProps {
  activities: CliToolActivityData[];
  room?: string | null;
}

export function CliToolActivityList({ activities, room }: CliToolActivityListProps) {
  const ui = useWorkspaceText();
  const [open, setOpen] = useState(false);
  const [restoreTarget, setRestoreTarget] = useState<{ backup: string; path: string } | null>(null);
  const [restoreNote, setRestoreNote] = useState<string | null>(null);
  if (!activities.length) return null;

  function statusLabel(status: string): string {
    if (status === "blocked") return ui("차단됨");
    if (status === "error") return ui("실패");
    if (status === "denied") return ui("거부됨");
    if (status === "timeout") return ui("시간 초과");
    if (status === "stopped") return ui("중단됨");
    return status;
  }

  return (
    <div className="border-workspace-divider bg-card/60 rounded-card border px-3 py-2">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((prev) => !prev)}
        className="text-meta text-muted-foreground hover:text-foreground flex w-full items-center justify-between gap-2 text-left"
      >
        <span className="flex items-center gap-1.5 font-medium">
          <Wrench aria-hidden="true" className="size-3.5 shrink-0" />
          <span>{ui("도구 {0}개 사용", [activities.length])}</span>
        </span>
        <span className="flex items-center gap-1">
          <span>{open ? ui("접기") : ui("펼치기")}</span>
          {open ? (
            <ChevronDown aria-hidden="true" className="size-3.5" />
          ) : (
            <ChevronRight aria-hidden="true" className="size-3.5" />
          )}
        </span>
      </button>
      {restoreNote && (
        <p role="status" className="text-meta text-muted-foreground pt-1">
          {restoreNote}
        </p>
      )}
      {open && (
        <ul className="border-workspace-divider mt-2 grid gap-1.5 border-t pt-2">
          {activities.map((item, idx) => {
            const detailObj =
              typeof item.detail === "object" && item.detail !== null ? item.detail : null;
            const backup = typeof detailObj?.backup === "string" ? detailObj.backup : null;
            const targetPath = typeof detailObj?.path === "string" ? detailObj.path : null;
            return (
              <li
                key={`${item.tool}-${idx}`}
                className="text-meta flex flex-wrap items-center justify-between gap-2"
              >
                <span className="min-w-0 wrap-anywhere">
                  <span className="font-medium">{item.connector_name}</span> · {item.summary}
                </span>
                <span className="flex items-center gap-1">
                  {backup && targetPath && room && (
                    <Button
                      type="button"
                      size="compact"
                      variant="ghost"
                      onClick={() => setRestoreTarget({ backup, path: targetPath })}
                    >
                      <RotateCcw aria-hidden="true" className="size-3" />
                      {ui("원본으로 복원")}
                    </Button>
                  )}
                  {item.pseudonymized && (
                    <WorkbenchStatus tone="success">{ui("가명처리됨")}</WorkbenchStatus>
                  )}
                  {item.status === "blocked" || item.status === "error" ? (
                    <WorkbenchStatus tone="danger">{statusLabel(item.status)}</WorkbenchStatus>
                  ) : item.status === "denied" ||
                    item.status === "timeout" ||
                    item.status === "stopped" ? (
                    <WorkbenchStatus tone="warning">{statusLabel(item.status)}</WorkbenchStatus>
                  ) : null}
                </span>
              </li>
            );
          })}
        </ul>
      )}
      <ConfirmDialog
        open={Boolean(restoreTarget)}
        onOpenChange={(isOpen) => {
          if (!isOpen) setRestoreTarget(null);
        }}
        title={ui("원본으로 복원할까요?")}
        description={ui("지금 파일을 백업해 둔 뒤 이전 원본으로 되돌립니다.")}
        cancelLabel={ui("취소")}
        confirmLabel={ui("원본으로 복원")}
        onConfirm={() => {
          if (!restoreTarget || !room) return;
          const t = restoreTarget;
          setRestoreTarget(null);
          void restoreWorkspaceBackup(room, t.backup, t.path)
            .then(() => setRestoreNote(ui("{0}을 원본으로 복원했습니다", [t.path])))
            .catch((err) =>
              setRestoreNote(err instanceof Error ? ui(err.message) : ui("원본으로 복원하지 못했습니다.")),
            );
        }}
      />
    </div>
  );
}
