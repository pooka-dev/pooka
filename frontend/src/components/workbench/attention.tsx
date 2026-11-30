"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useRef, useState } from "react";
import { ListChecks } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ControlTooltip } from "@/components/ui/tooltip";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Notice, useWorkbenchData } from "./shared";

export type AttentionItem = {
  kind: "login" | "consent" | "document" | "notice";
  room_id: string;
  room_title: string | null;
  run_id: string;
  rule_id: string | null;
  title: string;
  occurred_at: string;
};

const labels = {
  notice: "공지 확인",
  login: "포털 로그인",
  consent: "외부 전송 확인",
  document: "문서 검토",
};

export function Attention({
  labelClassName,
  onChoose,
}: {
  labelClassName?: string;
  onChoose: (item: AttentionItem, reopen: (message?: string) => void) => void;
}) {
  const ui = useWorkspaceText();
  const [open, setOpen] = useState(false);
  const [selecting, setSelecting] = useState(false);
  const [selectionError, setSelectionError] = useState("");
  const destination = useRef<AttentionItem>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const query = useWorkbenchData<AttentionItem[]>("attention", false, open);

  async function choose(item: AttentionItem) {
    setSelecting(true);
    setSelectionError("");
    try {
      const latest = await query.refetch();
      if (latest.isError) return;
      if (!latest.data?.some((row) => row.run_id === item.run_id && row.kind === item.kind)) {
        setSelectionError("이미 처리됐거나 더 이상 볼 수 없는 항목입니다.");
        return;
      }
      destination.current = item;
      setOpen(false);
    } finally {
      setSelecting(false);
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!selecting) setOpen(next);
        if (next) setSelectionError("");
      }}
    >
      <ControlTooltip label={ui("확인 필요")}>
        <DialogTrigger asChild>
          <Button ref={trigger} type="button" size="compact" variant="ghost" aria-label={ui("확인 필요")}>
            <ListChecks aria-hidden="true" />
            <span className={labelClassName}>{ui("확인 필요")}</span>
          </Button>
        </DialogTrigger>
      </ControlTooltip>
      <DialogContent
        onCloseAutoFocus={(event) => {
          if (!destination.current) return;
          const item = destination.current;
          destination.current = null;
          event.preventDefault();
          trigger.current?.focus();
          onChoose(item, (message) => {
            setOpen(true);
            if (message) setSelectionError(message);
          });
        }}
        className="max-h-[85dvh] w-[calc(100%_-_1.5rem)] overflow-y-auto"
      >
        <DialogHeader>
          <DialogTitle>{ui("확인 필요")}</DialogTitle>
          <DialogDescription>{ui("로그인, 발신 동의, 공지 확인, 문서 검토가 필요한 방을 엽니다.")}</DialogDescription>
        </DialogHeader>
        <Notice error={query.error} />
        {selectionError && (
          <p role="alert" className="text-status-danger text-body">
            {ui(selectionError)}
          </p>
        )}
        {query.isPending && (
          <p role="status" className="text-body">{ui("확인할 작업을 불러오고 있습니다…")}
          </p>
        )}
        {query.data?.length === 0 && <p className="text-body">{ui("현재 확인할 작업이 없습니다.")}</p>}
        {!!query.data?.length && (
          <ul className="grid gap-1">
            {query.data.map((item) => (
              <li key={item.kind + item.run_id}>
                <Button
                  variant="outline"
                  className="grid w-full justify-start gap-0.5 py-1.5 text-left"
                  disabled={selecting}
                  onClick={() => void choose(item)}
                >
                  <span>{ui(labels[item.kind])} · {item.title}</span>
                  <span className="text-meta text-muted-foreground">
                    {item.room_title || ui("채팅방")} ·{" "}
                    <time dateTime={item.occurred_at}>
                      {new Date(item.occurred_at).toLocaleString(ui.locale)}
                    </time>
                  </span>
                </Button>
              </li>
            ))}
          </ul>
        )}
      </DialogContent>
    </Dialog>
  );
}
