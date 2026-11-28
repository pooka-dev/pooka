"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useEffect, useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { apiClient } from "@/lib/api-client";
import { Notice, checkboxClass, disclosureClass, hintClass, type RuntimeInfo } from "./shared";

export interface ExecutionScope {
  engine: string;
  evidence_refs: string[];
  additional_terms?: string[];
  additional_aliases?: import("./alias-panel").WorkAlias[];
}
/** `body` is the exact request text a consent sends; show it as received, never re-serialized. */
type Preview = {
  preview_id: string;
  expires_in_seconds: number;
  payload: Record<string, unknown>;
  destination: string;
  body: string;
  body_sha256: string;
  body_bytes: number;
};

export function ExternalPreview({
  path,
  scope,
  runtime,
  disabled,
  execute,
}: {
  path: string;
  scope: ExecutionScope;
  runtime: RuntimeInfo;
  disabled: boolean;
  execute: (id: string) => void;
}) {
  const ui = useWorkspaceText();
  const previewButton = useRef<HTMLButtonElement>(null);
  const approval = useRef<HTMLDivElement>(null);
  const [consent, setConsent] = useState(false);
  const [expired, setExpired] = useState(false);
  const preview = useMutation({
    mutationFn: () =>
      apiClient.post<Preview>(path + "/preview", { ...scope, allow_external: false }),
    retry: false,
    onSuccess: () => {
      setConsent(false);
      setExpired(false);
    },
  });
  useEffect(() => {
    if (!preview.data) return;
    const timer = window.setTimeout(() => {
      if (approval.current?.contains(document.activeElement)) previewButton.current?.focus();
      setConsent(false);
      setExpired(true);
    }, preview.data.expires_in_seconds * 1000);
    return () => clearTimeout(timer);
  }, [preview.data]);
  const data = preview.data;
  return (
    <section className="rounded-card min-w-0 space-y-3 border p-3" aria-label={ui("외부 전송 확인")}>
      <Button
        ref={previewButton}
        size="sm"
        variant="outline"
        disabled={disabled || preview.isPending}
        onClick={() => {
          setConsent(false);
          preview.mutate();
        }}
      >
        {preview.isPending
          ? ui("기기에서 가명처리 중…")
          : expired
            ? ui("전송 내용 다시 확인")
            : ui("전송 내용 미리보기")}
      </Button>
      <Notice error={preview.error} />
      {expired && (
        <p role="status" className="text-body text-status-warning">{ui("미리보기가 만료됐습니다. 전송 내용을 다시 확인하세요.")}
        </p>
      )}
      {data && (
        <>
          {!expired && (
            <p className={hintClass}>{ui("이번에 {0}에 보낼 내용입니다. 원문이 남아 있으면 마스킹 표현을 추가한 뒤 다시 확인하세요.", [runtime.label])}
            </p>
          )}
          <div
            role="region"
            aria-label={ui("가명 처리된 내용")}
            className="text-body bg-muted rounded-card focus-visible:outline-ring max-h-64 min-w-0 space-y-2 overflow-auto p-2 focus-visible:outline-2 focus-visible:outline-offset-2"
          >
            {(Array.isArray(data.payload.messages) ? data.payload.messages : []).map(
              (message, i) => (
                <pre key={i} className="wrap-anywhere whitespace-pre-wrap">
                  {typeof message?.content === "string" ? message.content : JSON.stringify(message)}
                </pre>
              ),
            )}
          </div>
          <details>
            <summary className={disclosureClass}>{ui("전체 전송 본문 · {0}바이트", [data.body_bytes.toLocaleString(ui.locale)])}
            </summary>
            <p className={hintClass}>
              SHA-256 <span className="font-mono break-all">{data.body_sha256}</span>
            </p>
            <pre
              data-testid="outbound-body"
              role="region"
              aria-label={ui("전체 전송 본문")}
              className="text-meta bg-muted rounded-card focus-visible:outline-ring max-h-60 min-w-0 overflow-auto p-2 wrap-anywhere whitespace-pre-wrap focus-visible:outline-2 focus-visible:outline-offset-2"
            >
              {data.body}
            </pre>
          </details>
          <p className="text-body wrap-anywhere">
            <span className="font-medium">{ui("받는 주소")}</span> {data.destination}
          </p>
          {!expired && (
            <div ref={approval} className="space-y-3">
              <label className="text-body flex items-start gap-2">
                <input
                  type="checkbox"
                  className={checkboxClass}
                  disabled={disabled}
                  checked={consent}
                  onChange={(e) => setConsent(e.target.checked)}
                />{ui("확인한 내용을 {0}에 전송하는 데 동의합니다.", [runtime.label])}
              </label>
              <Button
                size="decision"
                disabled={disabled || !consent}
                onClick={() => {
                  setConsent(false);
                  preview.reset();
                  execute(data.preview_id);
                }}
              >{ui("승인한 내용으로 실행")}
              </Button>
            </div>
          )}
        </>
      )}
    </section>
  );
}
