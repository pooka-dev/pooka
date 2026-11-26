"use client";

import { useEffect, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { apiClient } from "@/lib/api-client";
import { Notice, hintClass, type RuntimeInfo } from "./shared";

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
      setConsent(false);
      setExpired(true);
    }, preview.data.expires_in_seconds * 1000);
    return () => clearTimeout(timer);
  }, [preview.data]);
  const data = preview.data;
  return (
    <div className="space-y-3 rounded-md border p-3">
      <Button
        size="sm"
        variant="outline"
        disabled={disabled || preview.isPending}
        onClick={() => {
          setConsent(false);
          preview.mutate();
        }}
      >
        {preview.isPending ? "기기에서 가명처리 중…" : "전송 내용 미리보기"}
      </Button>
      <Notice error={preview.error} />
      {data && !expired && (
        <>
          <p className={hintClass}>
            이번에 {runtime.label}에 보낼 내용입니다. 원문이 남아 있으면 마스킹 표현을 추가한 뒤
            다시 확인하세요.
          </p>
          <div className="bg-muted max-h-64 space-y-2 overflow-auto rounded p-2 text-sm">
            {(Array.isArray(data.payload.messages) ? data.payload.messages : []).map(
              (message, i) => (
                <pre key={i} className="break-words whitespace-pre-wrap">
                  {typeof message?.content === "string" ? message.content : JSON.stringify(message)}
                </pre>
              ),
            )}
          </div>
          <details>
            <summary className="cursor-pointer text-sm">
              전체 전송 본문 · {data.body_bytes.toLocaleString("ko-KR")}바이트
            </summary>
            <p className={hintClass}>
              받는 주소 <span className="break-all">{data.destination}</span> · SHA-256{" "}
              <span className="font-mono break-all">{data.body_sha256}</span>
            </p>
            <pre
              data-testid="outbound-body"
              className="bg-muted max-h-60 overflow-auto rounded p-2 text-xs break-all whitespace-pre-wrap"
            >
              {data.body}
            </pre>
          </details>
          <label className="flex gap-2 text-sm">
            <input
              type="checkbox"
              disabled={disabled}
              checked={consent}
              onChange={(e) => setConsent(e.target.checked)}
            />
            확인한 내용을 {runtime.label}에 전송하는 데 동의합니다.
          </label>
          <Button
            size="decision"
            disabled={disabled || !consent}
            onClick={() => {
              setConsent(false);
              preview.reset();
              execute(data.preview_id);
            }}
          >
            승인한 내용으로 실행
          </Button>
        </>
      )}
      {expired && (
        <p role="status" className={hintClass}>
          미리보기가 만료됐습니다. 전송 내용을 다시 확인하세요.
        </p>
      )}
    </div>
  );
}
