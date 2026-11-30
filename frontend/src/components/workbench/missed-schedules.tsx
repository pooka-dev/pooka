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
};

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
  function decide(row: Missed, decision: "confirm" | "skip") {
    action.mutate(
      () =>
        apiClient.post(
          "/workbench/" + roomPath(row.room_id) + "/monitors/" + row.rule_id + "/" + decision,
        ),
      {
        onSuccess: () => {
          if (decision === "confirm") {
            toast.success(ui("{0} 실행을 요청했습니다.", [row.rule_name]), {
              action: { label: ui("채팅방 열기"), onClick: () => onOpenRoom(row.room_id) },
            });
          }
        },
      },
    );
  }
  const description = ui("놓친 회차를 예약별로 모았습니다. 시작을 선택하면 한 번 실행합니다.");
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
            </div>
            <div className="flex flex-wrap gap-2">
              <Button
                size="decision"
                disabled={action.isPending}
                onClick={() => decide(row, "confirm")}
              >{ui("지금 한 번 실행")}
              </Button>
              <Button
                variant="outline"
                size="decision"
                disabled={action.isPending}
                onClick={() => decide(row, "skip")}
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
