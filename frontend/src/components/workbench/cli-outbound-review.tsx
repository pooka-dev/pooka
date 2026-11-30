"use client";

import { ShieldCheck } from "lucide-react";
import { useRef, useState } from "react";
import { ChatDetailPanel } from "@/components/chat/chat-detail-panel";
import layout from "@/components/chat/conversation-layout.module.css";
import { Button } from "@/components/ui/button";
import { ControlTooltip } from "@/components/ui/tooltip";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { VeilInputSwitch } from "./veil-input-switch";

export type CliInputComparison = {
  id: string;
  original: string;
  masked: string;
  queued?: boolean;
};

export function CliOutboundReview({ comparison, limited, preparing, engine }: {
  comparison?: CliInputComparison;
  limited?: boolean;
  preparing?: boolean;
  engine?: string;
}) {
  const ui = useWorkspaceText();
  const trigger = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [originalId, setOriginalId] = useState<string>();
  const original = !!comparison && originalId === comparison.id;

  return (
    <>
      <ControlTooltip label={ui("전송 내용 확인")}>
        <Button
          ref={trigger}
          type="button"
          variant="ghost"
          size="compact"
          aria-label={ui("전송 내용 확인")}
          aria-haspopup="dialog"
          aria-expanded={open}
          onClick={() => {
            setOriginalId(undefined);
            setOpen(true);
          }}
        >
          <ShieldCheck aria-hidden="true" />
          <span className={layout.toolbarLabel}>{ui("전송 내용")}</span>
        </Button>
      </ControlTooltip>
      {open && (
        <ChatDetailPanel
          title={ui("전송 내용")}
          subtitle={engine}
          docked={false}
          closeLabel={ui("전송 내용 닫기")}
          invoker={trigger.current}
          onClose={() => {
            setOriginalId(undefined);
            setOpen(false);
          }}
          actions={comparison && (
            <VeilInputSwitch view={original ? "original" : "masked"}
              onChange={(next) => setOriginalId(next === "original" ? comparison.id : undefined)} />
          )}
        >
          {comparison ? (
            <div className="flex min-h-0 min-w-0 flex-1 flex-col gap-3 p-4">
              <p className="text-meta text-muted-foreground">
                {ui(original ? "기기에 있는 이번 입력의 원문입니다."
                  : comparison.queued ? "실행 대기열에 들어간 가명 입력입니다."
                  : "POOKA가 실행기에 넘기도록 준비한 본문입니다. 최근 대화를 포함한 경우 함께 표시됩니다.")}
              </p>
              <pre
                key={comparison.id + (original ? ":original" : ":masked")}
                role="region"
                // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- Allow keyboard scrolling.
                tabIndex={0}
                aria-label={ui(original ? "원문" : "가명 전송값")}
                className="text-body bg-muted rounded-card focus-visible:outline-ring min-h-0 min-w-0 flex-1 overflow-auto overscroll-contain p-3 wrap-anywhere whitespace-pre-wrap focus-visible:outline-2"
              >
                {original ? comparison.original : comparison.masked}
              </pre>
            </div>
          ) : (
            <p role="status" className="text-body text-muted-foreground p-4">
              {ui(limited ? "이번 전송 본문이 화면에 표시할 수 있는 크기를 넘었습니다."
                : preparing ? "기기에서 가명처리 중…"
                : "이 방에서 새 메시지를 보내면 전송 내용을 확인할 수 있습니다.")}
            </p>
          )}
        </ChatDetailPanel>
      )}
    </>
  );
}
