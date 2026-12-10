"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useRef, useState } from "react";
import { ListChecks } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ChatDetailPanel } from "@/components/chat/chat-detail-panel";
import { Notice, useWorkbenchData } from "./shared";

export type AttentionItem = {
  kind: "login" | "captcha" | "consent" | "document" | "notice";
  room_id: string;
  room_title: string | null;
  run_id: string;
  rule_id: string | null;
  title: string;
  occurred_at: string;
};

const labels = {
  notice: "공지 확인",
  captcha: "CAPTCHA 확인",
  login: "포털 로그인",
  consent: "외부 전송 확인",
  document: "문서 검토",
};

export function Attention({
  count,
  onChoose,
}: {
  count: number | null;
  onChoose: (item: AttentionItem, reopen: (message?: string) => void) => void;
}) {
  const ui = useWorkspaceText();
  const [open, setOpen] = useState(false);
  const [selecting, setSelecting] = useState(false);
  const [selectionError, setSelectionError] = useState("");
  const trigger = useRef<HTMLButtonElement>(null);
  const query = useWorkbenchData<AttentionItem[]>("attention", 10_000, open);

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
      setOpen(false);
      onChoose(item, (message) => {
        setOpen(true);
        if (message) setSelectionError(message);
      });
    } finally {
      setSelecting(false);
    }
  }

  return (
    <>
      <Button ref={trigger} type="button" variant={open ? "secondary" : "ghost"}
        className="w-full justify-start gap-2.5 px-2 font-normal pointer-coarse:min-h-11 [&_svg]:size-[calc(4em/3)]" aria-label={ui("확인 필요")}
        aria-expanded={open} disabled={selecting}
        aria-describedby={count ? "workspace-attention-count" : undefined}
        onClick={() => { setSelectionError(""); setOpen(!open); }}>
        <ListChecks aria-hidden="true" className="text-muted-foreground" />
        <span className="min-w-0 flex-1 truncate text-left">{ui("확인 필요")}</span>
        {!!count && <span id="workspace-attention-count" className="bg-status-warning/15 text-status-warning rounded-full px-1.5 text-meta tabular-nums">{count}</span>}
      </Button>
      {open && <ChatDetailPanel pane="attention" title={ui("확인 필요")} closeLabel={ui("닫기")} invoker={trigger.current}
        onClose={() => { if (selecting) return false; setOpen(false); }}>
        <div className="min-h-0 flex-1 space-y-3 overflow-y-auto overscroll-contain p-3">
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
        </div>
      </ChatDetailPanel>}
    </>
  );
}
