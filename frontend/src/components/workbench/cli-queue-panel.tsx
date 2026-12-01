import { useState } from "react";
import { ChevronDown, ChevronUp, CornerDownRight, ListEnd, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useWorkspaceText } from "@/lib/workspace-copy";
import type { QueuedCliMessage } from "./cli-message-queue";

export function CliQueuePanel({ items, sendingId, canSend, onSend, onDrop }: {
  items: QueuedCliMessage[];
  sendingId: string | null;
  canSend: (item: QueuedCliMessage) => boolean;
  onSend: (item: QueuedCliMessage, opener: HTMLButtonElement) => void;
  onDrop: (item: QueuedCliMessage) => void;
}) {
  const ui = useWorkspaceText();
  const [open, setOpen] = useState(true);
  if (!items.length) return null;
  const Chevron = open ? ChevronUp : ChevronDown;
  return (
    <section data-cli-queue aria-label={ui("대기 중")} className="bg-card/70 border-workspace-divider min-w-0 rounded-lg border px-2 py-1">
      <Button type="button" size="compact" variant="ghost" aria-expanded={open}
        aria-controls="cli-queue-items" onClick={() => setOpen(!open)}>
        {ui("대기 {0}건", [items.length])}
        <Chevron aria-hidden="true" />
      </Button>
      <ul id="cli-queue-items" hidden={!open} className="max-h-40 overflow-y-auto overscroll-contain">
        {items.map((item) => (
          <li key={item.id} className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5 px-1 py-0.5">
            <div className="flex min-w-32 flex-1 items-start gap-2">
              <ListEnd className="text-muted-foreground mt-0.5 size-4 shrink-0" aria-hidden="true" />
              <div className="min-w-0">
                <p title={item.text} className="text-body line-clamp-2 wrap-anywhere">{item.text}</p>
                <p className="text-meta text-muted-foreground">
                  {ui(item.uncertain && sendingId !== item.id
                    ? "추가 입력의 전달을 확인하지 못했습니다."
                    : sendingId === item.id ? "실행기에 전달하는 중" : "이 창에서 전송 대기")}
                </p>
              </div>
            </div>
            <div className="ml-auto flex shrink-0 items-center gap-0.5">
              <Button type="button" size="compact" variant="ghost" className="pointer-coarse:min-h-11"
                disabled={!canSend(item)} onClick={(event) => onSend(item, event.currentTarget)}>
                <CornerDownRight aria-hidden="true" />
                {ui(sendingId === item.id ? "입력 확인 중…" : "지금 보내기")}
              </Button>
              <Button type="button" size="icon-sm" variant="ghost" className="pointer-coarse:size-11"
                aria-label={ui("Remove from queue")} title={ui("Remove from queue")}
                disabled={sendingId === item.id} onClick={() => onDrop(item)}>
                <X aria-hidden="true" />
              </Button>
            </div>
          </li>
        ))}
      </ul>
      <p hidden={!open} className="text-meta text-muted-foreground px-1 pb-0.5">
        {ui("앱을 다시 시작하면 이 대기 목록은 사라집니다.")}
      </p>
    </section>
  );
}
