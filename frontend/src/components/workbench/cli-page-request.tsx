"use client";

import { useEffect, useId, useRef, useState } from "react";
import { StatusWidget, type StatusTone } from "@/components/chat/status-widget";
import { Button } from "@/components/ui/button";
import type { CliPageReadData, CliPageRequestData, PageAction, PageBrowser } from "@/lib/cli-agui";
import { useWorkspaceText, type WorkspaceText } from "@/lib/workspace-copy";

function host(url: string) {
  try {
    return new URL(url).host;
  } catch {
    return url;
  }
}

const BROWSER_LABEL: Record<PageBrowser, string> = { "ego-lite": "ego lite", chrome: "Chrome" };

function actionLabel(ui: WorkspaceText, step: PageAction) {
  switch (step.type) {
    case "click":
      return "selector" in step ? ui("클릭: {0}", [step.selector]) : ui("클릭: “{0}”", [step.text]);
    case "type":
      return ui("입력: {0} ← {1}", [step.selector, step.text]);
    case "press":
      return ui("키 누르기: {0}", [step.key]);
    case "wait":
      return ui("기다리기: {0}ms", [step.ms]);
  }
}

/** The steps exactly as they will run, with the real values that will reach the site. */
function PageActions({ actions }: { actions: PageAction[] }) {
  const ui = useWorkspaceText();
  return (
    <ol aria-label={ui("실행할 브라우저 동작")}
      className="text-meta bg-muted w-full list-decimal space-y-0.5 rounded-md py-1 pr-2 pl-6 font-mono wrap-anywhere whitespace-pre-wrap">
      {actions.map((step, index) => <li key={index}>{actionLabel(ui, step)}</li>)}
    </ol>
  );
}

/**
 * Asks the user before a runner reads a page. Focus stays in the composer until they act.
 * Every runner reads through the same browser profile, so a site signed in once stays signed in.
 */
export function CliPageRequest({ request, runner, endpoint, disabled, onDecided }: {
  request: CliPageRequestData;
  runner: string;
  endpoint: string;
  disabled: boolean;
  onDecided: () => void;
}) {
  const ui = useWorkspaceText();
  const selectId = useId();
  const [error, setError] = useState("");
  const [waiting, setWaiting] = useState(false);
  const choices = request.browsers ?? [];
  // The setting's browser may have been uninstalled; start from one that is there.
  const [browser, setBrowser] = useState<PageBrowser | undefined>(
    request.browser && choices.includes(request.browser) ? request.browser : choices[0],
  );
  const sending = useRef(false);
  // The server refuses an unanswered request after `seconds`; the card goes away with it.
  const expire = useRef(onDecided);
  useEffect(() => {
    expire.current = onDecided;
  });
  useEffect(() => {
    const timer = window.setTimeout(() => expire.current(), request.seconds * 1000);
    return () => window.clearTimeout(timer);
  }, [request.seconds]);

  async function decide(allow: boolean) {
    if (disabled || sending.current) return;
    sending.current = true;
    setWaiting(true);
    setError("");
    try {
      const response = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ request: request.id, allow, ...(allow && browser ? { browser } : {}) }),
      });
      const result = await response.json();
      if (!response.ok || result.decided !== true) {
        throw new Error(typeof result.detail === "string" ? result.detail : ui("결정을 전달하지 못했습니다."));
      }
      onDecided();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : ui("결정을 전달하지 못했습니다."));
    } finally {
      sending.current = false;
      setWaiting(false);
    }
  }

  const actions = request.actions ?? [];
  return (
    <StatusWidget kind="page-request" tone="attention"
      title={actions.length
        ? ui("{0}가 이 페이지에서 동작한 뒤 읽으려 합니다", [runner])
        : ui("{0}가 이 페이지를 읽으려 합니다", [runner])}
      meta={browser && choices.length < 2
        ? ui("{0} · 한 번만 읽기", [BROWSER_LABEL[browser]])
        : ui("내 브라우저 · 한 번만 읽기")}
      detail={actions.length
        ? ui("허용하면 이 기기의 브라우저에서 아래 동작을 순서대로 한 뒤 한 번 읽습니다. 입력과 클릭에는 보이는 실제 값이 그대로 쓰여 이 사이트에 전달됩니다. 모델에는 개인정보를 가명처리한 본문 앞 12,000자만 보냅니다. {0}초 안에 답하지 않으면 하지 않습니다.", [request.seconds])
        : ui("허용하면 이 기기의 브라우저에서 한 번 읽고, 개인정보를 가명처리한 본문 앞 12,000자만 보냅니다. {0}초 안에 답하지 않으면 읽지 않습니다.", [request.seconds])}
      code={request.url}
      action={<>
        {actions.length > 0 && <PageActions actions={actions} />}
        {choices.length > 1 && (
          <label htmlFor={selectId} className="text-meta flex items-center gap-1">
            {ui("읽을 브라우저")}
            <select id={selectId} value={browser} disabled={disabled || waiting}
              className="border-input bg-background h-7 rounded-md border px-1"
              onChange={(event) => setBrowser(event.target.value as PageBrowser)}>
              {choices.map((choice) => <option key={choice} value={choice}>{BROWSER_LABEL[choice]}</option>)}
            </select>
          </label>
        )}
        <Button type="button" size="compact" disabled={disabled || waiting} onClick={() => void decide(true)}>
          {actions.length ? ui("동작과 읽기 허용") : ui("읽기 허용")}
        </Button>
        <Button type="button" size="compact" variant="outline" disabled={disabled || waiting}
          onClick={() => void decide(false)}>{ui("거부")}</Button>
        {error && <p role="alert" className="text-status-danger text-meta w-full">{error}</p>}
      </>} />
  );
}

const outcome: Record<CliPageReadData["status"], { tone: StatusTone; title: string }> = {
  reading: { tone: "progress", title: "페이지 읽는 중" },
  read: { tone: "success", title: "페이지 읽음" },
  login: { tone: "attention", title: "로그인 필요" },
  error: { tone: "danger", title: "페이지를 읽지 못함" },
  refused: { tone: "danger", title: "읽지 않은 주소" },
};

/** The user signs in in their browser while the runner's tool call waits, then the page is read again. */
function PageLogin({ page, endpoint, disabled }: { page: CliPageReadData; endpoint?: string; disabled: boolean }) {
  const ui = useWorkspaceText();
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  const browser = page.browser ? BROWSER_LABEL[page.browser] : ui("브라우저");
  const need = page.need === "captcha" ? ui("보안 확인") : ui("로그인");

  async function answer(retry: boolean) {
    if (!endpoint || disabled || sending) return;
    setSending(true);
    setError("");
    try {
      const response = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ request: page.id, retry }),
      });
      const result = await response.json();
      if (!response.ok || result.decided !== true) {
        throw new Error(typeof result.detail === "string" ? result.detail : ui("결정을 전달하지 못했습니다."));
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : ui("결정을 전달하지 못했습니다."));
    } finally {
      setSending(false);
    }
  }

  return (
    <StatusWidget kind="page-login" tone="attention"
      title={page.need === "captcha" ? ui("보안 확인 필요") : ui("로그인 필요")}
      meta={`${host(page.url)} · ${browser}`}
      detail={ui("{0} 창에서 {1}을 마친 뒤 {1} 완료를 누르면 같은 페이지를 다시 읽습니다. {2}초 안에 누르지 않으면 읽지 않고 계속합니다.", [browser, need, page.seconds ?? 0])}
      action={<>
        <Button type="button" size="compact" disabled={disabled || sending || !endpoint} onClick={() => void answer(true)}>
          {ui("{0} 완료 · 다시 읽기", [need])}
        </Button>
        <Button type="button" size="compact" variant="outline" disabled={disabled || sending || !endpoint}
          onClick={() => void answer(false)}>{ui("읽지 않고 계속")}</Button>
        {error && <p role="alert" className="text-status-danger text-meta w-full">{error}</p>}
      </>} />
  );
}

/** What each approved or refused page read sent, so the user can see the masked text afterwards. */
export function CliPageReads({ pages, loginEndpoint, disabled = false }: {
  pages: CliPageReadData[];
  loginEndpoint?: string;
  disabled?: boolean;
}) {
  const ui = useWorkspaceText();
  return (
    <div className="grid gap-1" aria-label={ui("에이전트 페이지 읽기")}>
      {pages.map((page) => {
        if (page.waiting) return <PageLogin key={page.id} page={page} endpoint={loginEndpoint} disabled={disabled} />;
        const { tone, title } = outcome[page.status];
        const size = page.chars === undefined ? "" : ui(page.truncated ? "{0}자 · 앞부분만" : "{0}자", [page.chars]);
        const steps = page.actions ? ui("동작 {0}/{1}", [page.actions.done, page.actions.total]) : "";
        return (
          <StatusWidget key={page.id} kind={`page-${page.status}`} tone={tone}
            title={[ui(title), steps, size].filter(Boolean).join(" · ")}
            meta={host(page.url)} detail={page.message ? ui(page.message) : undefined}
            action={page.preview ? (
              <details className="text-meta w-full">
                <summary className="cursor-pointer">{ui("보낸 내용 보기")}</summary>
                <pre className="bg-muted mt-1 max-h-48 overflow-auto rounded-md p-2 whitespace-pre-wrap wrap-anywhere">{page.preview}</pre>
              </details>
            ) : undefined} />
        );
      })}
    </div>
  );
}
