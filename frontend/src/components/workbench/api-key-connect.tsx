"use client";

import { KeyRound } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { apiKeyBridge, type ApiRunner } from "@/api/api-keys";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Input } from "@/components/ui/input";
import { useApiKey } from "@/domain/runtime/use-api-key";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { cn } from "@/lib/utils";
import { Notice, safeLink, type RuntimeInfo } from "./shared";

/** Where each provider's API sends the pseudonymized chat. */
const HOSTS: Record<ApiRunner, string> = {
  anthropic: "api.anthropic.com",
  openai: "api.openai.com",
  google: "generativelanguage.googleapis.com",
};

export function useApiKeyBridge() {
  const [available, setAvailable] = useState(false);
  useEffect(() => setAvailable(apiKeyBridge() !== undefined), []);
  return available;
}

/**
 * Connects one provider with the user's own API key. The key is checked with the provider, kept in
 * the OS keychain by the desktop app, and never shown again: only its last four characters are.
 */
export function ApiKeyConnect({ runtime, className }: {
  runtime: RuntimeInfo & { id: ApiRunner };
  className?: string;
}) {
  const ui = useWorkspaceText();
  const desktop = useApiKeyBridge();
  const { save, remove, error } = useApiKey(runtime.id);
  const [editing, setEditing] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [key, setKey] = useState("");
  const field = useId();
  const input = useRef<HTMLInputElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const disconnectButton = useRef<HTMLButtonElement>(null);
  const status = useRef<HTMLSpanElement>(null);
  const consoleUrl = safeLink(runtime.install_url);
  const busy = save.isPending || remove.isPending;

  useEffect(() => {
    if (editing) input.current?.focus();
  }, [editing]);

  function close() {
    setEditing(false);
    setKey("");
    save.reset();
    requestAnimationFrame(() => opener.current?.focus());
  }

  if (!desktop) {
    return (
      <p className={cn("text-body text-muted-foreground", className)}>
        {runtime.available ? ui(runtime.detail) : ui("API 키는 데스크톱 앱에서 연결할 수 있습니다.")}
      </p>
    );
  }

  return (
    <div className={cn("text-body min-w-0 space-y-2", className)}>
      <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
        <span ref={status} tabIndex={-1} role="status" className="min-w-0 wrap-anywhere">
          {runtime.available ? ui(runtime.detail) : ui("API 키 연결 필요")}
        </span>
        {runtime.available ? (
          <Button ref={disconnectButton} type="button" size="compact" variant="ghost" disabled={busy}
            onClick={() => { remove.reset(); setConfirming(true); }}>
            {ui("연결 해제")}
          </Button>
        ) : !editing && (
          <Button ref={opener} type="button" size="compact" variant="outline" onClick={() => setEditing(true)}>
            <KeyRound aria-hidden="true" />{ui("API 키로 연결")}
          </Button>
        )}
      </div>
      {editing && !runtime.available && (
        <form className="space-y-2" onSubmit={(event) => {
          event.preventDefault();
          const value = key.trim();
          if (!value) return;
          save.mutate(value, {
            onSuccess: () => {
              setKey("");
              setEditing(false);
              save.reset();
              requestAnimationFrame(() => status.current?.focus());
            },
          });
        }}>
          <label htmlFor={field} className="text-meta block font-medium">{ui("{0} 키", [runtime.label])}</label>
          <Input id={field} ref={input} type="password" value={key} autoComplete="off" spellCheck={false}
            className="h-8 w-full max-w-md" onChange={(event) => setKey(event.target.value)} />
          <p className="text-meta text-muted-foreground">
            {ui("키는 이 기기의 키체인에 암호화해 저장하고, 저장한 뒤에는 끝 4자리만 보여 줍니다. 보내는 내용은 CLI와 같이 가명처리합니다. 이 기기 → {0}", [HOSTS[runtime.id]])}
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <Button type="submit" size="compact" disabled={!key.trim() || busy}>
              {save.isPending ? ui("확인하고 있습니다…") : ui("확인하고 저장")}
            </Button>
            <Button type="button" size="compact" variant="ghost" disabled={busy} onClick={close}>{ui("취소")}</Button>
            {consoleUrl && (
              <a href={consoleUrl} target="_blank" rel="noreferrer"
                className="text-link text-meta focus-visible:outline-ring underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-offset-2">
                {ui("{0} 키 발급", [runtime.label])}
              </a>
            )}
          </div>
        </form>
      )}
      {!confirming && <Notice error={error} />}
      <ConfirmDialog
        open={confirming}
        onOpenChange={(open) => { if (!remove.isPending) setConfirming(open); }}
        title={ui("{0} 연결을 해제할까요?", [runtime.label])}
        description={ui("이 기기에 저장한 키를 지웁니다. 공급자 쪽 키를 폐기하려면 {0} 콘솔에서 직접 하세요.", [runtime.label])}
        cancelLabel={ui("취소")}
        confirmLabel={ui("연결 해제")}
        destructive
        loading={remove.isPending}
        returnFocus={disconnectButton.current}
        onConfirm={() => remove.mutate(undefined, { onSettled: () => setConfirming(false) })}
      />
    </div>
  );
}
