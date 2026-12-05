"use client";

import { SquareTerminal } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { CliAccountEngine } from "@/api/cli-accounts";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Input } from "@/components/ui/input";
import { useCliAccount } from "@/domain/runtime/use-cli-account";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { cn } from "@/lib/utils";
import { AntigravityMethodSelect, type AntigravityMethod } from "./antigravity-login-method";
import { InstallCommandDetails } from "./runner-install";
import { Notice, safeLink, type RuntimeInfo } from "./shared";

export function isCliAccount(id: string): id is CliAccountEngine {
  return id === "codex" || id === "claude" || id === "agy";
}

/** Antigravity CLI has no sign-out command; the user signs out in the CLI itself. */
const signsOutInCli = (id: CliAccountEngine) => id === "agy";

/**
 * Connects one installed CLI to the user's subscription account. The CLI's own sign-in opens the
 * browser; this shows progress, a fallback link to the sign-in page and, in settings, disconnect.
 */
export function CliConnect({ runtime, allowDisconnect = false, className }: {
  runtime: RuntimeInfo & { id: CliAccountEngine };
  allowDisconnect?: boolean;
  className?: string;
}) {
  const ui = useWorkspaceText();
  const account = useCliAccount(runtime.id);
  const [confirming, setConfirming] = useState(false);
  const [code, setCode] = useState("");
  const [method, setMethod] = useState<AntigravityMethod>("google");
  // After the terminal opens, check the doctor every 5 s: 5 minutes for a sign-in, 10 for an install.
  const [terminal, setTerminal] = useState<{ since: number; install: boolean }>();
  const terminalSince = terminal?.since;
  const installing = terminal?.install === true;
  const connectButton = useRef<HTMLButtonElement>(null);
  const cancelButton = useRef<HTMLButtonElement>(null);
  const disconnectButton = useRef<HTMLButtonElement>(null);
  // Sign-in state is per CLI; another account's sign-in belongs to the account list, not here.
  const added = runtime.account?.source === "added" ? runtime.account.id ?? null : null;
  const login = (account.status?.account ?? null) === added ? account.status : undefined;
  const otherWaiting = account.status?.state === "waiting" && login === undefined;
  const waiting = login?.state === "waiting";
  const signInUrl = waiting ? safeLink(login.url) : undefined;
  const installUrl = safeLink(runtime.install_url);
  const unsupported = runtime.protocol === "unsupported";
  const agy = runtime.id === "agy";
  const inApp = !agy || method === "google";
  const viaTerminal = !agy || method !== "api-key";
  const busy = account.start.isPending || account.cancel.isPending || account.submitCode.isPending
    || account.terminal.isPending || account.install.isPending || account.disconnect.isPending;
  const { recheck } = account;
  const installed = runtime.installed && !unsupported;
  useEffect(() => {
    if (terminal === undefined) return;
    if (runtime.available) {
      setTerminal(undefined);
      return;
    }
    const limit = (terminal.install ? 10 : 5) * 60_000;
    const timer = window.setInterval(() => {
      if (Date.now() - terminal.since > limit) setTerminal(undefined);
      else void recheck();
    }, 5000);
    return () => window.clearInterval(timer);
  }, [terminal, runtime.available, recheck]);
  // Once the installed CLI is found, the next step is signing in, so focus that button.
  useEffect(() => {
    if (!installing || !installed) return;
    setTerminal(undefined);
    focusSoon(connectButton);
  }, [installing, installed]);
  // The replacing button renders after the query update, so focus moves once it exists.
  const focusNext = useRef<{ current: HTMLButtonElement | null } | null>(null);
  const focusSoon = (target: { current: HTMLButtonElement | null }) => { focusNext.current = target; };
  useEffect(() => {
    const target = focusNext.current?.current;
    if (!target) return;
    focusNext.current = null;
    target.focus({ preventScroll: true });
  });

  let message: string;
  if (otherWaiting) message = ui("다른 {0} 계정의 로그인이 진행 중입니다.", [runtime.label]);
  else if (waiting && agy) message = ui("로그인 페이지에서 Google 계정으로 로그인한 뒤 표시된 코드를 붙여넣으세요.");
  else if (waiting) message = ui("브라우저에서 {0} 로그인을 마치면 자동으로 연결됩니다.", [runtime.label]);
  else if (runtime.available) message = ui("계정 연결됨");
  else if (installing) message = ui("터미널에서 {0} 설치를 마치면 자동으로 확인합니다.", [runtime.label]);
  else if (!runtime.installed || unsupported) message = runtime.detail ? ui(runtime.detail) : ui("미감지");
  else if (terminalSince !== undefined) message = ui("터미널에서 {0} 로그인을 마치면 자동으로 확인합니다.", [runtime.label]);
  else if (login?.state === "failed" && login.detail) message = ui(login.detail);
  else message = ui("{0} 계정 연결이 필요합니다.", [runtime.label]);

  const codeForm = (
    <form className="text-meta mt-1 flex min-w-0 flex-wrap items-center gap-2" onSubmit={(event) => {
      event.preventDefault();
      const value = code.trim();
      if (value) account.submitCode.mutate(value, { onSuccess: () => setCode("") });
    }}>
      <Input aria-label={ui("로그인 코드")} value={code} autoComplete="off" spellCheck={false}
        placeholder={agy ? ui("코드 또는 도착한 페이지 주소") : undefined}
        className="h-8 w-56 max-w-full" onChange={(event) => setCode(event.target.value)} />
      <Button type="submit" size="compact" variant="outline" disabled={!code.trim() || busy}>
        {ui("코드 보내기")}
      </Button>
    </form>
  );

  return (
    <div className={cn("text-body min-w-0 space-y-1", className)}>
      {agy && installed && !runtime.available && !waiting && !otherWaiting && terminalSince === undefined && (
        <AntigravityMethodSelect value={method} onChange={setMethod} disabled={busy} />
      )}
      <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
        <span role="status" className="min-w-0 wrap-anywhere">{message}</span>
        {otherWaiting ? (
          <Button type="button" size="compact" variant="ghost" disabled={busy}
            onClick={() => account.cancel.mutate(undefined)}>{ui("그 로그인 취소")}</Button>
        ) : waiting ? (
          <>
            {signInUrl && (
              <a href={signInUrl} target="_blank" rel="noreferrer"
                className="text-link focus-visible:outline-ring underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-offset-2">
                {ui("로그인 페이지 열기")}
              </a>
            )}
            <Button ref={cancelButton} type="button" size="compact" variant="ghost" disabled={busy}
              onClick={() => account.cancel.mutate(undefined, { onSuccess: () => focusSoon(connectButton) })}>
              {ui("연결 취소")}
            </Button>
          </>
        ) : runtime.available ? (
          allowDisconnect && !added && (!signsOutInCli(runtime.id) ? (
            <Button ref={disconnectButton} type="button" size="compact" variant="ghost" disabled={busy}
              onClick={() => { account.disconnect.reset(); setConfirming(true); }}>
              {ui("연결 해제")}
            </Button>
          ) : (
            <span className="text-meta text-muted-foreground">{ui("{0}의 로그인 해제는 {0}에서 직접 하세요.", [runtime.label])}</span>
          ))
        ) : runtime.installed && !unsupported ? (
          <>
            {inApp && (
              <Button ref={connectButton} type="button" size="compact" variant="outline" disabled={busy}
                onClick={() => account.start.mutate(added, { onSuccess: () => focusSoon(cancelButton) })}>
                {login?.state === "failed" ? ui("다시 연결") : ui("{0} 연결", [runtime.label])}
              </Button>
            )}
            {!added && viaTerminal && <Button type="button" size="compact" variant={inApp ? "ghost" : "outline"} disabled={busy}
              title={ui("운영체제 터미널을 열고 {0}의 공식 로그인 명령을 실행합니다.", [runtime.label])}
              onClick={() => account.terminal.mutate(undefined, {
                onSuccess: () => setTerminal({ since: Date.now(), install: false }),
              })}>
              <SquareTerminal aria-hidden="true" />{ui("터미널에서 연결")}
            </Button>}
          </>
        ) : (
          <>
            {runtime.install_command && (
              <Button type="button" size="compact" variant="outline" disabled={busy}
                title={ui("운영체제 터미널을 열고 {0}의 공식 설치 명령을 보여 줍니다. 실행 전에 터미널에서 확인합니다.", [runtime.label])}
                onClick={() => account.install.mutate(undefined, {
                  onSuccess: () => setTerminal({ since: Date.now(), install: true }),
                })}>
                <SquareTerminal aria-hidden="true" />{unsupported ? ui("터미널에서 업데이트") : ui("터미널에서 설치")}
              </Button>
            )}
            {installing && (
              <Button type="button" size="compact" variant="ghost" disabled={busy} onClick={() => void recheck()}>
                {ui("다시 점검")}
              </Button>
            )}
            {installUrl && (
              <a href={installUrl} target="_blank" rel="noreferrer"
                className="text-link focus-visible:outline-ring underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-offset-2">
                {unsupported ? ui("업데이트 안내") : ui("설치 안내")}
              </a>
            )}
          </>
        )}
      </div>
      {!installed && !runtime.available && runtime.install_command && (
        <InstallCommandDetails command={runtime.install_command}
          onCopied={() => setTerminal({ since: Date.now(), install: true })} />
      )}
      {/* In settings the account list owns an added account's code input. */}
      {waiting && runtime.id === "claude" && !(allowDisconnect && added) && (
        <details className="text-meta">
          <summary className="cursor-pointer">{ui("브라우저에 로그인 코드가 표시되나요?")}</summary>
          {codeForm}
        </details>
      )}
      {/* Antigravity's sign-in page always shows a code instead of returning to the CLI. */}
      {waiting && agy && !(allowDisconnect && added) && codeForm}
      {!confirming && <Notice error={account.error} />}
      <ConfirmDialog
        open={confirming}
        onOpenChange={(open) => { if (!account.disconnect.isPending) setConfirming(open); }}
        title={ui("{0} 연결을 해제할까요?", [runtime.label])}
        description={ui("이 기기의 {0} 로그인이 해제됩니다. 터미널과 다른 앱에서 {0}를 쓰려면 다시 로그인해야 합니다.", [runtime.label])}
        cancelLabel={ui("취소")}
        confirmLabel={ui("연결 해제")}
        destructive
        loading={account.disconnect.isPending}
        returnFocus={disconnectButton.current}
        onConfirm={() => account.disconnect.mutate(undefined, {
          onSuccess: () => { setConfirming(false); focusSoon(connectButton); },
        })}
      >
        <Notice error={account.disconnect.error} />
      </ConfirmDialog>
    </div>
  );
}
