"use client";

import { Terminal } from "lucide-react";
import { useState, type Ref } from "react";

import { StatusWidget, type StatusTone } from "@/components/chat/status-widget";
import { Button } from "@/components/ui/button";
import { useWorkspaceLanguage, useWorkspaceText } from "@/lib/workspace-copy";

export type RunStep =
  | "accepted" | "connecting" | "running" | "saving" | "saved" | "save_failed"
  | "failed" | "stopping" | "stopped" | "unconfirmed" | "unknown";

const steps: Record<RunStep, { label: string; tone: StatusTone }> = {
  accepted: { label: "요청을 보내는 중", tone: "progress" },
  connecting: { label: "응답 준비 중", tone: "progress" },
  running: { label: "응답 중", tone: "progress" },
  saving: { label: "답변 저장 중", tone: "progress" },
  saved: { label: "저장 완료", tone: "success" },
  save_failed: { label: "답변을 저장하지 못했습니다", tone: "danger" },
  failed: { label: "실행 실패", tone: "danger" },
  stopping: { label: "중지하는 중", tone: "progress" },
  stopped: { label: "사용자가 중단함", tone: "neutral" },
  unconfirmed: { label: "중지 요청 후 결과를 확인하지 못했습니다", tone: "attention" },
  unknown: { label: "전송 또는 완료 확인 불가", tone: "attention" },
};

/** The current run of this window, shown where its reply starts. One card follows every event of the run. */
export function RunActivity({ runner, step, startedAt, canOpen, viewing, opener, onOpen }: {
  runner: string;
  step: RunStep;
  startedAt: number;
  canOpen: boolean;
  viewing: boolean;
  opener: Ref<HTMLButtonElement>;
  onOpen: () => void;
}) {
  const ui = useWorkspaceText();
  const locale = useWorkspaceLanguage();
  const started = new Date(startedAt);
  const [checked, setChecked] = useState(() => ({ step, at: new Date() }));
  if (checked.step !== step) setChecked({ step, at: new Date() });
  const clock = new Intl.DateTimeFormat(locale, { hour: "2-digit", minute: "2-digit" });
  const { label, tone } = steps[step];
  const uncertain = tone === "attention";

  return (
    <StatusWidget kind="run" tone={tone} title={ui(label)}
      meta={<>
        <span>{runner}</span>
        <span aria-hidden="true">·</span>
        <time dateTime={started.toISOString()}>{clock.format(started)}</time>
      </>}
      detail={uncertain ? ui("마지막 확인 {0}", [clock.format(checked.at)]) : undefined}
      action={canOpen && (
        <Button ref={opener} type="button" size="compact" variant="ghost" className="-ml-2"
          aria-controls="cli-session-panel" aria-expanded={viewing} onClick={onOpen}>
          <Terminal aria-hidden="true" />
          {ui("{0} 세션 보기", [runner])}
        </Button>
      )} />
  );
}
