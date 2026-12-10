"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { ChatDetailPanel } from "@/components/chat/chat-detail-panel";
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
  open,
  onDismiss,
  onOpenRoom,
}: {
  missed: ReturnType<typeof useMissedSchedules>;
  open: boolean;
  onDismiss: () => void;
  onOpenRoom: (roomId: string) => void;
}) {
  const ui = useWorkspaceText();
  const rows = missed.data;
  const action = useWorkbenchAction(missed.refetch);
  if (!open || !rows?.length) return null;
  function dismiss() {
    action.reset();
    onDismiss();
    requestAnimationFrame(() => {
      if (document.activeElement !== document.body) return;
      Array.from(document.querySelectorAll<HTMLElement>("[data-schedule-heading], [data-chat-room-heading]"))
        .find((heading) => heading.getClientRects().length)?.focus({ preventScroll: true });
    });
  }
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
              <h3 className="text-body font-semibold wrap-anywhere">{row.rule_name}</h3>
              <p className={hintClass}>
                {ui("{0} · {1}회", [row.room_title || ui("대화"), row.missed_count])}
              </p>
              {row.first_due && <p className={hintClass}>{ui("첫 미실행 시각 {0}", [
                formatMissedTime(row.first_due, row.timezone, ui.locale),
              ])}</p>}
              {!row.can_run && <p className={hintClass}>{ui("현재 실행이 끝나면 시작할 수 있습니다.")}</p>}
            </div>
            <div className="flex flex-wrap gap-1">
              <Button
                size="compact"
                variant="secondary"
                disabled={action.isPending || !row.can_run}
                onClick={() => runSchedules([row], "sequential")}
              >{ui("지금 한 번 실행")}
              </Button>
              <Button
                variant="ghost"
                size="compact"
                disabled={action.isPending || !row.can_run}
                onClick={() => skip(row)}
              >{ui("건너뛰기")}
              </Button>
              <Button
                variant="ghost"
                size="compact"
                disabled={action.isPending}
                onClick={() => {
                  dismiss();
                  onOpenRoom(row.room_id);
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
          <p className={hintClass}>{ui("동시 실행은 시스템의 여유 메모리에 맞춰 시작합니다.")}</p>
        </div>
      )}
      <Notice error={action.error} />
      <Button
        variant="ghost"
        className="justify-self-start"
        disabled={action.isPending}
        onClick={dismiss}
      >{ui("나중에 확인")}
      </Button>
    </>
  );

  return (
    <ChatDetailPanel pane="missedSchedules" title={ui("놓친 예약")} closeLabel={ui("닫기")} focusOnOpen={false}
      onClose={() => {
        if (action.isPending) return false;
        dismiss();
      }}>
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto overscroll-contain p-3">
        <p className={hintClass}>{description}</p>
        {decisions}
      </div>
    </ChatDetailPanel>
  );
}
