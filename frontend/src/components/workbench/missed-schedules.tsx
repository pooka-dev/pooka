"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useId, useLayoutEffect, useRef } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { apiClient } from "@/lib/api-client";
import {
  Notice,
  hintClass,
  roomPath,
  sectionClass,
  useWorkbenchAction,
  useWorkbenchData,
} from "./shared";

type Missed = {
  room_id: string;
  rule_id: string;
  room_title: string | null;
  rule_name: string;
  missed_count: number;
  first_due: string | null;
  definition_revision: string;
  can_run: boolean;
  timezone: string;
};

type BatchMode = "sequential" | "parallel";

function formatMissedTime(timestamp: string, timeZone: string, locale: string) {
  const date = new Date(timestamp);
  const options = { dateStyle: "medium", timeStyle: "short" } as const;
  try {
    return new Intl.DateTimeFormat(locale, { ...options, timeZone }).format(date);
  } catch (error) {
    if (!(error instanceof RangeError)) throw error;
    if (Number.isNaN(date.getTime())) return timestamp;
    return `${new Intl.DateTimeFormat(locale, { ...options, timeZone: "UTC" }).format(date)} UTC`;
  }
}

export function useMissedSchedules() {
  return useWorkbenchData<Missed[]>("schedules/missed", (rows) => (rows ? 10_000 : 3000));
}

export function MissedSchedules({
  missed,
  startup,
  open,
  onDismiss,
  onOpenRoom,
  onRestoreFocus,
}: {
  missed: ReturnType<typeof useMissedSchedules>;
  startup: boolean;
  open: boolean;
  onDismiss: () => void;
  onOpenRoom: (roomId: string) => void;
  onRestoreFocus: () => void;
}) {
  const ui = useWorkspaceText();
  const rows = missed.data;
  const heading = useRef<HTMLHeadingElement>(null);
  const priorFocus = useRef<HTMLElement | null>(null);
  const requestedRoom = useRef<string | null>(null);
  const titleId = useId();
  const action = useWorkbenchAction(missed.refetch);

  useLayoutEffect(() => {
    if (startup) heading.current?.focus();
  }, [rows?.length, startup]);

  if (!rows?.length) return null;
  const runnable = rows.filter((row) => row.can_run);
  function runSchedules(schedules: Missed[], mode: BatchMode) {
    action.mutate(async () => {
      const { queued, skipped } = await apiClient.post<{ queued: number; skipped: number }>(
        "/workbench/schedules/missed/run",
        {
          mode,
          schedules: schedules.map(({ rule_id, missed_count, first_due, definition_revision }) =>
            ({ rule_id, missed_count, first_due, definition_revision })),
        },
      );
      const [only] = schedules;
      const id = "missed-schedules-queued";
      const skippedNotice = ui("대기열에 추가되지 않은 예약 {0}건을 다시 확인하세요.", [skipped]);
      if (!queued) {
        toast.info(skippedNotice, { id });
        return;
      }
      const room = only && schedules.every(({ room_id }) => room_id === only.room_id) ? only.room_id : undefined;
      const title = only && schedules.length === 1
        ? ui("{0} 실행을 요청했습니다.", [only.rule_name])
        : ui("예약 {0}건을 대기열에 추가했습니다.", [queued]);
      toast.success(title, {
        id,
        description: skipped ? skippedNotice : undefined,
        action: room ? { label: ui("채팅방 열기"), onClick: () => onOpenRoom(room) } : undefined,
      });
    });
  }

  function skip(row: Missed) {
    action.mutate(() => apiClient.post(
      "/workbench/" + roomPath(row.room_id) + "/monitors/" + row.rule_id + "/skip",
    ));
  }
  const description = ui("예정 시각에 실행되지 않은 회차입니다. 실행을 선택하면 예약별로 한 번 대기열에 추가합니다.");
  const decisions = (
    <>
      <ul aria-label={ui("놓친 예약")} className="space-y-2">
        {rows.map((row) => (
          <li key={row.rule_id} className={sectionClass}>
            <div>
              <h2 className="text-heading font-semibold wrap-anywhere">{row.rule_name}</h2>
              <p className={hintClass}>
                {ui("{0} · {1}회", [row.room_title || ui("대화"), row.missed_count])}
              </p>
              {row.first_due && <p className={hintClass}>{ui("첫 미실행 시각 {0}", [
                formatMissedTime(row.first_due, row.timezone, ui.locale),
              ])}</p>}
              {!row.can_run && <p className={hintClass}>{ui("현재 실행이 끝나면 시작할 수 있습니다.")}</p>}
            </div>
            <div className="flex flex-wrap gap-2">
              <Button
                size="decision"
                disabled={action.isPending || !row.can_run}
                onClick={() => runSchedules([row], "sequential")}
              >{ui("지금 한 번 실행")}
              </Button>
              <Button
                variant="outline"
                size="decision"
                disabled={action.isPending || !row.can_run}
                onClick={() => skip(row)}
              >{ui("건너뛰기")}
              </Button>
              <Button
                variant="ghost"
                size="decision"
                disabled={action.isPending}
                onClick={() => {
                  if (!startup) requestedRoom.current = row.room_id;
                  onDismiss();
                  if (startup) onOpenRoom(row.room_id);
                }}
              >{ui("채팅방 열기")}
              </Button>
            </div>
          </li>
        ))}
      </ul>
      {runnable.length > 1 && (
        <div className="grid gap-2 border-t pt-3">
          <div className="flex flex-wrap gap-2">
            <Button size="decision" disabled={action.isPending} onClick={() => runSchedules(runnable, "sequential")}>
              {ui("모두 순차 실행")}
            </Button>
            <Button size="decision" variant="outline" disabled={action.isPending} onClick={() => runSchedules(runnable, "parallel")}>
              {ui("모두 동시 실행")}
            </Button>
          </div>
          <p className={hintClass}>{ui("동시 실행은 여유 메모리에 따라 최대 2건씩 시작합니다.")}</p>
        </div>
      )}
      <Notice error={action.error} />
      <Button
        variant="ghost"
        className="justify-self-start"
        disabled={action.isPending}
        onClick={() => {
          action.reset();
          onDismiss();
        }}
      >{ui("나중에 확인")}
      </Button>
    </>
  );

  if (startup) {
    return (
      <section aria-labelledby={titleId} className="min-w-0 flex-1 overflow-auto">
        <div className="mx-auto grid max-w-3xl gap-4 p-4 sm:p-6">
          <header className="space-y-1">
            <h1 id={titleId} ref={heading} tabIndex={-1} className="text-title font-semibold">{ui("예약")}
            </h1>
            <p className="text-body text-muted-foreground">{description}</p>
          </header>
          {decisions}
        </div>
      </section>
    );
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(open) => {
        if (!open && !action.isPending) {
          action.reset();
          onDismiss();
        }
      }}
    >
      <DialogContent
        className="max-h-[calc(100dvh-2rem)] overflow-auto"
        onOpenAutoFocus={() => {
          priorFocus.current =
            document.activeElement instanceof HTMLElement ? document.activeElement : null;
        }}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          const opener = priorFocus.current;
          const restore = () => {
            if (opener?.isConnected && opener !== document.body && opener.getClientRects().length) {
              opener.focus({ preventScroll: true });
              if (document.activeElement === opener) return;
            }
            onRestoreFocus();
          };
          const room = requestedRoom.current;
          requestedRoom.current = null;
          if (room) queueMicrotask(() => { restore(); onOpenRoom(room); });
          else requestAnimationFrame(restore);
        }}
      >
        <DialogHeader>
          <DialogTitle>{ui("놓친 예약")}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        {decisions}
      </DialogContent>
    </Dialog>
  );
}
