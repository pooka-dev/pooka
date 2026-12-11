"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { artifactErrorText } from "@/lib/artifact-runtime";
import { haltArtifactFrame, onArtifactEscape } from "@/lib/artifact-runtime/desktop";
import { useWorkspaceText } from "@/lib/workspace-copy";

const PING_MS = 1000;
const HALT_AFTER_MS = 5000;

interface ArtifactFrameProps {
  /** The full document to run; null while it is still being prepared. */
  document: string | null;
  title: string;
  className?: string;
  /** Buttons shown next to a runtime error (fix request, view source). */
  errorActions?: (message: string) => ReactNode;
}

/**
 * Runs an HTML or React artifact in a sandboxed frame with no same-origin access (P04).
 * Only signals from this frame are read; a frame that stops answering is halted.
 */
export function ArtifactFrame({ document: doc, title, className, errorActions }: ArtifactFrameProps) {
  const ui = useWorkspaceText();
  const frame = useRef<HTMLIFrameElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const [run, setRun] = useState(0);
  const name = useMemo(() => `pooka-artifact-${crypto.randomUUID()}`, [run, doc]); // eslint-disable-line react-hooks/exhaustive-deps
  const [ready, setReady] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [halted, setHalted] = useState(false);

  useEffect(() => {
    setReady(false);
    setError(null);
    setHalted(false);
  }, [doc, run]);

  useEffect(() => {
    if (!doc || halted) return;
    let lastAnswer = Date.now();
    let ping = 0;
    const onMessage = (event: MessageEvent) => {
      if (!frame.current || event.source !== frame.current.contentWindow) return;
      const data = event.data as { type?: unknown; message?: unknown } | null;
      if (!data || typeof data !== "object") return;
      if (data.type === "pooka-pong" || data.type === "pooka-ready") lastAnswer = Date.now();
      if (data.type === "pooka-ready") setReady(true);
      if (data.type === "pooka-error") setError(artifactErrorText(data.message) || ui("알 수 없는 오류"));
    };
    window.addEventListener("message", onMessage);
    const timer = window.setInterval(() => {
      if (Date.now() - lastAnswer > HALT_AFTER_MS) {
        window.clearInterval(timer);
        setHalted(true);
        haltArtifactFrame(name);
        return;
      }
      frame.current?.contentWindow?.postMessage({ type: "pooka-ping", id: ++ping }, "*");
    }, PING_MS);
    return () => {
      window.removeEventListener("message", onMessage);
      window.clearInterval(timer);
    };
  }, [doc, halted, name, ui]);

  const escape = useCallback(() => {
    if (!box.current) return;
    const panel = box.current.closest("[data-artifact-panel]") ?? box.current;
    panel.querySelector<HTMLElement>("button:not([disabled]), [href], [tabindex='0']")?.focus();
  }, []);
  useEffect(() => onArtifactEscape(escape), [escape]);

  if (halted) {
    return (
      <div ref={box} className="flex h-full min-h-72 flex-col items-center justify-center gap-2 rounded-md border p-6">
        <p role="alert" className="text-body">
          {ui("결과물이 응답하지 않아 멈췄습니다")}
        </p>
        <Button type="button" size="compact" variant="outline" onClick={() => setRun((n) => n + 1)}>
          <RotateCcw aria-hidden="true" className="size-3" />
          {ui("다시 실행")}
        </Button>
      </div>
    );
  }

  return (
    <div ref={box} className="flex h-full min-h-72 flex-col gap-1">
      {!ready && !error && (
        <p role="status" className="text-meta text-muted-foreground">
          {ui("결과물을 준비하는 중…")}
        </p>
      )}
      {error && (
        <div role="alert" className="text-meta border-status-danger/40 bg-status-danger/5 flex flex-wrap items-center gap-2 rounded-md border px-2 py-1">
          <span className="min-w-0 flex-1 break-words">{ui("결과물 실행 중 오류: {0}", [error])}</span>
          {errorActions?.(error)}
        </div>
      )}
      {doc && (
        <iframe
          key={name}
          ref={frame}
          name={name}
          title={title}
          sandbox="allow-scripts"
          srcDoc={doc}
          className={className ?? "h-full min-h-72 w-full flex-1 rounded-md border bg-white"}
        />
      )}
    </div>
  );
}
