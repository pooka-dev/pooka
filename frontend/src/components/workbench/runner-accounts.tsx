"use client";

import { Plus } from "lucide-react";
import { useEffect, useState } from "react";
import type { AccountEngine, AddedAccount } from "@/api/runner-accounts";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Input } from "@/components/ui/input";
import { useCliAccount } from "@/domain/runtime/use-cli-account";
import { useRunnerAccounts } from "@/domain/runtime/use-runner-accounts";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { useCliRunGuardStore } from "@/stores/cli-run-guard-store";
import { Notice, WorkbenchStatus, hintClass, safeLink, type RuntimeAccount, type RuntimeInfo } from "./shared";

const methodNames: Record<string, string> = {
  "claude.ai": "Claude 구독",
  chatgpt: "ChatGPT 계정",
};

const planName = (plan: string) => plan.charAt(0).toUpperCase() + plan.slice(1);

export function useAccountSummary() {
  const ui = useWorkspaceText();
  return (account: RuntimeAccount | null | undefined, fallback: string) => {
    const details = [
      account?.method ? ui(methodNames[account.method] ?? account.method) : null,
      account?.plan ? planName(account.plan) : null,
    ].filter(Boolean).join(" · ");
    return [account?.email ?? fallback, details].filter(Boolean).join(" · ");
  };
}

/**
 * Accounts for one CLI, as in Orca's agent account settings: the device's own sign-in plus added
 * accounts, each kept in its own folder. Switching affects new runs only.
 */
export function RunnerAccounts({ runtime }: { runtime: RuntimeInfo & { id: AccountEngine } }) {
  const ui = useWorkspaceText();
  const summary = useAccountSummary();
  const accounts = useRunnerAccounts(runtime.id);
  const login = useCliAccount(runtime.id);
  const runActive = useCliRunGuardStore((state) => state.busy);
  const [switched, setSwitched] = useState(false);
  const [removing, setRemoving] = useState<AddedAccount>();
  const [code, setCode] = useState("");
  const list = accounts.list;
  const active = list?.active ?? null;
  const systemAccount = runtime.account?.source === "system" ? runtime.account : null;
  const status = login.status;
  const signingIn = status?.state === "waiting" ? status.account ?? null : undefined;
  const signInUrl = status?.state === "waiting" ? safeLink(status.url) : undefined;
  const busy = accounts.add.isPending || accounts.choose.isPending || accounts.remove.isPending
    || login.start.isPending || login.cancel.isPending;
  const running = (account: AddedAccount) => account.in_use || (account.id === active && runActive);
  const refetchAccounts = accounts.refetch;

  // `in_use` is read with the list, so read it again when a chat run ends.
  useEffect(() => {
    if (!runActive) void refetchAccounts();
  }, [runActive, refetchAccounts]);

  const choose = (account: string | null) => accounts.choose.mutate(account, {
    onSuccess: () => setSwitched(runActive),
  });

  const row = (key: string, name: string, detail: string, isActive: boolean, actions: React.ReactNode) => (
    <li key={key} className="flex min-w-0 flex-wrap items-center justify-between gap-2 rounded-md border px-3 py-2"
      data-testid={`runner-account-${runtime.id}-${key}`}>
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-1">
          <span className="font-medium wrap-anywhere">{name}</span>
          {isActive && <WorkbenchStatus tone="success">{ui("활성")}</WorkbenchStatus>}
        </div>
        <p className={`${hintClass} wrap-anywhere`}>{detail}</p>
      </div>
      <div className="flex flex-wrap items-center gap-1">{actions}</div>
    </li>
  );

  return (
    <section className="space-y-2" aria-label={ui("{0} 계정", [runtime.label])}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="font-medium">{ui("계정")}</h4>
        <Button type="button" size="compact" variant="outline" disabled={busy || signingIn !== undefined}
          onClick={() => accounts.add.mutate(undefined)}>
          <Plus aria-hidden="true" />{ui("계정 추가")}
        </Button>
      </div>
      <ul className="space-y-1">
        {row(
          "system",
          ui("시스템 기본값"),
          summary(systemAccount, ui("이 기기의 기본 로그인을 사용합니다.")),
          active === null,
          <>
            {signingIn === null && (
              <Button type="button" size="compact" variant="ghost" disabled={busy}
                onClick={() => login.cancel.mutate()}>{ui("연결 취소")}</Button>
            )}
            {active !== null && (
              <Button type="button" size="compact" variant="ghost" disabled={busy} onClick={() => choose(null)}>
                {ui("사용")}
              </Button>
            )}
          </>,
        )}
        {list?.accounts.map((account) => row(
          account.id,
          account.label,
          account.signed_in ? summary(account.account, "") : ui("로그인이 필요합니다."),
          account.id === active,
          <>
            {signingIn === account.id ? (
              <>
                {signInUrl && (
                  <a href={signInUrl} target="_blank" rel="noreferrer"
                    className="text-link underline underline-offset-2">{ui("로그인 페이지 열기")}</a>
                )}
                <Button type="button" size="compact" variant="ghost" disabled={busy}
                  onClick={() => login.cancel.mutate()}>{ui("연결 취소")}</Button>
              </>
            ) : !account.signed_in && (
              <Button type="button" size="compact" variant="outline" disabled={busy || signingIn !== undefined}
                onClick={() => login.start.mutate(account.id)}>{ui("로그인")}</Button>
            )}
            {account.id !== active && account.signed_in && (
              <Button type="button" size="compact" variant="ghost" disabled={busy}
                onClick={() => choose(account.id)}>{ui("사용")}</Button>
            )}
            <Button type="button" size="compact" variant="ghost"
              disabled={busy || signingIn === account.id || running(account)}
              title={running(account) ? ui("실행이 끝난 뒤 지울 수 있습니다.") : undefined}
              onClick={() => setRemoving(account)}>{ui("삭제")}</Button>
          </>,
        ))}
      </ul>
      {signingIn !== undefined && signingIn !== null && runtime.id === "claude" && (
        <form className="flex min-w-0 flex-wrap items-center gap-2 text-meta" onSubmit={(event) => {
          event.preventDefault();
          const value = code.trim();
          if (value) login.submitCode.mutate(value, { onSuccess: () => setCode("") });
        }}>
          <span>{ui("브라우저에 로그인 코드가 표시되면 붙여넣으세요.")}</span>
          <Input aria-label={ui("로그인 코드")} value={code} autoComplete="off" spellCheck={false}
            className="h-8 w-56 max-w-full" onChange={(event) => setCode(event.target.value)} />
          <Button type="submit" size="compact" variant="outline" disabled={!code.trim() || busy}>
            {ui("코드 보내기")}
          </Button>
        </form>
      )}
      {status?.state === "failed" && status.account && status.detail && (
        <p role="status" className={hintClass}>{ui(status.detail)}</p>
      )}
      <p className={hintClass}>
        {switched
          ? ui("실행 중인 작업은 끝날 때까지 이전 계정을 씁니다. 다음 실행부터 새 계정을 씁니다.")
          : ui("추가한 계정은 이 기기의 앱 데이터 폴더에 따로 로그인합니다. 바꾸면 다음 실행부터 적용됩니다.")}
      </p>
      <Notice error={accounts.error ?? login.error} />
      <ConfirmDialog
        open={removing !== undefined}
        onOpenChange={(open) => { if (!open && !accounts.remove.isPending) setRemoving(undefined); }}
        title={ui("{0} 계정을 삭제할까요?", [removing?.label ?? ""])}
        description={ui("이 계정의 로그인과 앱에 저장된 폴더를 지웁니다. 이 기기의 기본 로그인은 그대로입니다.")}
        cancelLabel={ui("취소")}
        confirmLabel={ui("삭제")}
        destructive
        loading={accounts.remove.isPending}
        onConfirm={() => removing && accounts.remove.mutate(removing.id, {
          onSuccess: () => setRemoving(undefined),
        })}
      >
        <Notice error={accounts.remove.error} />
      </ConfirmDialog>
    </section>
  );
}
