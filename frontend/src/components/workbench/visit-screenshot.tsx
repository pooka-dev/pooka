"use client";

import { useState } from "react";
import { ChevronDown, ChevronRight, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { ImageZoom } from "@/components/kibo-ui/image-zoom";
import { apiClient } from "@/lib/api-client";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { Notice, hintClass, useWorkbenchAction } from "./shared";

interface VisitScreenshotProps {
  /** Path prefix ending with `/monitors` (without `/workbench`). */
  monitorsPath: string;
  runId: string;
  screenshotFileId?: string | null;
  expiresAt?: string | null;
  status?: string | null;
  refresh: () => Promise<unknown>;
}

function remainingDays(expiresAt: string | null | undefined): number | null {
  if (!expiresAt) return null;
  const ms = Date.parse(expiresAt) - Date.now();
  if (!Number.isFinite(ms) || ms <= 0) return 0;
  return Math.max(1, Math.ceil(ms / 86_400_000));
}

export function VisitScreenshot({
  monitorsPath,
  runId,
  screenshotFileId,
  expiresAt,
  status,
  refresh,
}: VisitScreenshotProps) {
  const ui = useWorkspaceText();
  const [open, setOpen] = useState(false);
  const [imgError, setImgError] = useState(false);
  const [retryCount, setRetryCount] = useState(0);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const remove = useWorkbenchAction(async () => {
    setOpen(false);
    await refresh();
  });

  const days = remainingDays(expiresAt);
  const expired = status === "EXPIRED" || (screenshotFileId && days === 0);

  if (status === "STORAGE_FULL") {
    return (
      <p className={hintClass}>
        {ui("저장 한도에 도달해 이 회차의 방문 화면을 저장하지 않았습니다.")}
      </p>
    );
  }
  if (status === "REDACTION_FAILED") {
    return (
      <p className={hintClass}>
        {ui("개인정보 가림을 확인할 수 없어 이 회차의 방문 화면을 저장하지 않았습니다.")}
      </p>
    );
  }
  if (status === "DELETED") {
    return <p className={hintClass}>{ui("방문 화면을 삭제했습니다.")}</p>;
  }
  if (expired) {
    return <p className={hintClass}>{ui("방문 화면 보관 기한(7일)이 만료되었습니다.")}</p>;
  }
  if (!screenshotFileId || status !== "SAVED") return null;

  const src =
    `/api/workbench/${monitorsPath}/runs/${runId}/screenshot` +
    (retryCount > 0 ? `?r=${retryCount}` : "");
  const deletePath = `/workbench/${monitorsPath}/runs/${runId}/screenshot`;

  return (
    <div className="space-y-2 pt-1">
      <div className="flex flex-wrap items-center gap-2">
        <Button
          type="button"
          size="sm"
          variant="outline"
          aria-expanded={open}
          onClick={() => {
            setOpen((prev) => {
              const next = !prev;
              if (next && imgError) {
                setImgError(false);
                setRetryCount((n) => n + 1);
              }
              return next;
            });
          }}
        >
          {open ? <ChevronDown className="mr-1 size-3.5" /> : <ChevronRight className="mr-1 size-3.5" />}
          {open
            ? ui("방문 화면 접기")
            : days !== null
              ? ui("방문 화면 보기 ({0}일 남음)", [days])
              : ui("방문 화면 보기")}
        </Button>
      </div>
      {open && (
        <div className="border-workspace-divider bg-muted/20 space-y-2 rounded-md border p-2">
          {imgError ? (
            <div className="space-y-2 py-2">
              <p role="alert" className="text-status-danger text-meta">
                {ui("방문 화면을 불러오지 못했습니다. 만료되었거나 삭제되었을 수 있습니다.")}
              </p>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => {
                  setImgError(false);
                  setRetryCount((n) => n + 1);
                  void refresh();
                }}
              >
                {ui("새로고침")}
              </Button>
            </div>
          ) : (
            <ImageZoom>
              {/* eslint-disable-next-line @next/next/no-img-element, jsx-a11y/no-noninteractive-element-interactions -- onError handles image load failure */}
              <img
                src={src}
                alt={ui("가림 처리된 방문 화면")}
                loading="lazy"
                onError={() => setImgError(true)}
                className="max-h-80 w-full rounded border object-contain"
              />
            </ImageZoom>
          )}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className={hintClass}>
              {ui("가림 처리됨 · 외부 미전송 · 7일 로컬 보관")}
            </span>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              disabled={remove.isPending}
              onClick={() => {
                remove.reset();
                setConfirmDelete(true);
              }}
            >
              <Trash2 className="mr-1 size-3.5" />
              {ui("지금 삭제")}
            </Button>
          </div>
        </div>
      )}
      {!confirmDelete && <Notice error={remove.error} />}
      <ConfirmDialog
        open={confirmDelete}
        onOpenChange={(next) => {
          if (!remove.isPending) setConfirmDelete(next);
        }}
        title={ui("이 회차의 방문 화면을 삭제할까요?")}
        description={ui("기기에서 가림 처리된 스크린샷만 삭제합니다. 저장된 텍스트 기록과 확정본은 유지됩니다.")}
        cancelLabel={ui("취소")}
        confirmLabel={ui("지금 삭제")}
        destructive
        loading={remove.isPending}
        onConfirm={() => {
          remove.mutate(() => apiClient.delete(deletePath), {
            onSuccess: () => setConfirmDelete(false),
          });
        }}
      >
        {confirmDelete && <Notice error={remove.error} />}
      </ConfirmDialog>
    </div>
  );
}
