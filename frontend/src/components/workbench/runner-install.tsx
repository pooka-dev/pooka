"use client";

import { Check, Copy, SquareTerminal } from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { useEgoLiteInstall } from "@/domain/runtime/use-ego-lite-install";
import { useCopyToClipboard } from "@/hooks/use-copy-to-clipboard";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { Notice, safeLink, type RuntimeInfo } from "./shared";

const POLL_MS = 5000;
const INSTALL_WINDOW_MS = 10 * 60_000;

/** The vendor's one-line installer, shown for copying. Copying counts as starting an install. */
export function InstallCommandDetails({ command, onCopied }: { command: string; onCopied: () => void }) {
  const ui = useWorkspaceText();
  const copy = useCopyToClipboard();
  return (
    <details className="text-meta">
      <summary className="cursor-pointer">{ui("설치 명령 보기")}</summary>
      <div className="mt-1 flex min-w-0 items-start gap-2">
        <code className="bg-muted rounded px-2 py-1 font-mono break-all">{command}</code>
        <Button type="button" size="icon-sm" variant="ghost"
          aria-label={copy.copied ? ui("설치 명령 복사됨") : ui("설치 명령 복사")}
          onClick={() => void copy.copy(command).then((copied) => { if (copied) onCopied(); })}>
          {copy.copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
        </Button>
      </div>
      <p className="text-muted-foreground mt-1">{ui("터미널에 붙여 넣어 실행하면 POOKA가 설치를 자동으로 확인합니다.")}</p>
    </details>
  );
}

/**
 * ego lite in the setup guide: install from the terminal where its vendor publishes a script
 * (macOS), otherwise the download page. Its command appears only after the app's first-run setup.
 */
export function EgoLiteInstall({ runtime }: { runtime: RuntimeInfo }) {
  const ui = useWorkspaceText();
  const { install, recheck } = useEgoLiteInstall();
  const [since, setSince] = useState<number>();
  const url = safeLink(runtime.install_url);

  useEffect(() => {
    if (since === undefined) return;
    if (runtime.available) {
      setSince(undefined);
      return;
    }
    const timer = window.setInterval(() => {
      if (Date.now() - since > INSTALL_WINDOW_MS) setSince(undefined);
      else void recheck();
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [since, runtime.available, recheck]);

  let message: string;
  if (runtime.available) message = ui("감지됨");
  else if (since !== undefined) message = ui("터미널에서 {0} 설치와 첫 설정을 마치면 자동으로 확인합니다.", [runtime.label]);
  else message = runtime.detail ? ui(runtime.detail) : ui("미감지");

  return (
    <div className="text-body min-w-0 flex-1 space-y-1">
      <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
        <span role="status" className="min-w-0 wrap-anywhere">{message}</span>
        {!runtime.available && runtime.install_command && (
          <Button type="button" size="compact" variant="outline" disabled={install.isPending}
            title={ui("운영체제 터미널을 열고 {0}의 공식 설치 명령을 보여 줍니다. 실행 전에 터미널에서 확인합니다.", [runtime.label])}
            onClick={() => install.mutate(undefined, { onSuccess: () => setSince(Date.now()) })}>
            <SquareTerminal aria-hidden="true" />{ui("터미널에서 설치")}
          </Button>
        )}
        {since !== undefined && (
          <Button type="button" size="compact" variant="ghost" onClick={() => void recheck()}>{ui("다시 점검")}</Button>
        )}
        {url && !runtime.available && (
          <a href={url} target="_blank" rel="noreferrer"
            className="text-link focus-visible:outline-ring underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-offset-2">
            {ui("{0} 공식 안내", [runtime.label])}
          </a>
        )}
      </div>
      {!runtime.available && runtime.install_command && (
        <InstallCommandDetails command={runtime.install_command} onCopied={() => setSince(Date.now())} />
      )}
      <Notice error={install.error} />
    </div>
  );
}
