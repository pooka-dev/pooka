"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { HttpAgent, type Message } from "@ag-ui/client";
import {
  AssistantRuntimeProvider,
  ComposerPrimitive,
  ExportedMessageRepository,
  type ThreadHistoryAdapter,
  MessagePrimitive,
  ThreadPrimitive,
  useAuiState,
} from "@assistant-ui/react";
import { fromAgUiMessages, useAgUiRuntime } from "@assistant-ui/react-ag-ui";
import { Button } from "@/components/ui/button";
import { cliEventStream } from "@/lib/cli-agui";
import {
  Notice,
  orderedRuntimes,
  fieldClass,
  hintClass,
  sectionClass,
  selectClass,
  useWorkbenchData,
  type Doctor,
} from "./shared";

type CliMessage = { role: "user" | "assistant"; content: string };
export function CliThread({ roomId }: { roomId: string }) {
  const doctor = useWorkbenchData<Doctor>("runtime/doctor");
  const history = useWorkbenchData<{ messages: CliMessage[] }>(
    "runtime/rooms/" + roomId + "/cli-chat",
  );
  const engines = orderedRuntimes(doctor.data, "chat").filter(
    (r) => ["codex", "claude"].includes(r.id) && r.available,
  );
  return (
    <section className={sectionClass}>
      <h3 className="font-semibold">구독 CLI 채팅</h3>
      <p className={hintClass}>
        실행할 때마다 이번 입력 한 건을 선택한 CLI에 전달합니다. 탐지된 개인정보는 기기에서
        가립니다. 문서의 파일·네트워크 접근 경계를 적용하려면 문서 탭에서 실행하세요.
      </p>
      <Notice error={doctor.error ?? history.error} />
      {history.isPending || doctor.isPending ? (
        <p role="status" className={hintClass}>
          연결 상태 확인 중…
        </p>
      ) : (
        history.data && (
          <InteractiveThread
            key={roomId}
            roomId={roomId}
            history={history.data.messages}
            engines={engines}
          />
        )
      )}
    </section>
  );
}

function InteractiveThread({
  roomId,
  history,
  engines,
}: {
  roomId: string;
  history: CliMessage[];
  engines: Doctor["runtimes"];
}) {
  const [engine, setEngine] = useState(engines[0]?.id ?? "");
  const [consent, setConsent] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const permit = useRef<string | null>(null);
  const previous = useRef(history);
  const agent = useMemo(
    () =>
      new HttpAgent({
        url: "/api/workbench/runtime/rooms/" + roomId + "/cli-chat",
        threadId: roomId,
        fetch: async (url, init) => {
          const id = permit.current;
          permit.current = null;
          setConsent(false);
          setError(null);
          if (!id) throw new Error("이번 입력의 외부 전송에 동의해 주세요.");
          const run = JSON.parse(String(init.body));
          const last = run.messages.at(-1);
          if (last?.role !== "user" || typeof last.content !== "string" || !last.content.trim())
            throw new Error("텍스트 메시지를 입력하세요.");
          const res = await fetch(url, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal: init.signal,
            body: JSON.stringify({
              engine: id,
              text: last.content,
              allow_external: true,
              protected: false,
            }),
          });
          if (!res.ok || !res.body) {
            const detail = await res.json().catch(() => null);
            throw new Error(detail?.detail || "CLI 연결에 실패했습니다.");
          }
          return new Response(cliEventStream(res.body, run.threadId, run.runId), {
            headers: { "Content-Type": "text/event-stream" },
          });
        },
      }),
    [roomId],
  );
  useEffect(
    () => () => {
      permit.current = null;
      agent.abortRun();
    },
    [agent],
  );
  const adapters = useMemo(() => {
    const messages = previous.current.map((m, i): Message => ({
      id: "history-" + i,
      role: m.role,
      content: m.content,
    }));
    const snapshot = ExportedMessageRepository.fromArray(fromAgUiMessages(messages));
    // FastAPI persists completed turns atomically before emitting done.
    const history: ThreadHistoryAdapter = { load: async () => snapshot, append: async () => {} };
    return { history };
  }, []);
  const runtime = useAgUiRuntime({ agent, adapters, onError: setError });
  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <ThreadPrimitive.Root className="space-y-3">
        <ThreadPrimitive.Viewport className="max-h-80 space-y-2 overflow-auto" aria-live="polite">
          <ThreadPrimitive.Messages>
            {({ message }) => (
              <MessagePrimitive.Root className="rounded border px-3 py-2 text-sm">
                <b>{message.role === "user" ? "나" : "CLI"}</b>
                <div className="break-words whitespace-pre-wrap">
                  <MessagePrimitive.Parts />
                </div>
              </MessagePrimitive.Root>
            )}
          </ThreadPrimitive.Messages>
        </ThreadPrimitive.Viewport>
        <Controls
          engines={engines}
          engine={engine}
          selectEngine={(v) => {
            setEngine(v);
            setConsent(false);
            permit.current = null;
          }}
          consent={consent}
          setConsent={(checked) => {
            setConsent(checked);
            permit.current = checked ? engine : null;
          }}
        />
        <Notice error={error} />
      </ThreadPrimitive.Root>
    </AssistantRuntimeProvider>
  );
}

function Controls({
  engines,
  engine,
  selectEngine,
  consent,
  setConsent,
}: {
  engines: Doctor["runtimes"];
  engine: string;
  selectEngine: (id: string) => void;
  consent: boolean;
  setConsent: (v: boolean) => void;
}) {
  const running = useAuiState((s) => s.thread.isRunning);
  return (
    <div className="space-y-3">
      <label className={fieldClass}>
        실행기
        <select
          className={selectClass}
          value={engine}
          disabled={running}
          onChange={(e) => selectEngine(e.target.value)}
        >
          <option value="">
            {engines.length ? "사용할 CLI 선택" : "실행 환경에서 CLI 설치·인증 상태를 확인하세요"}
          </option>
          {engines.map((r) => (
            <option key={r.id} value={r.id}>
              {r.label}
            </option>
          ))}
        </select>
      </label>
      <ComposerPrimitive.Root className="space-y-2">
        <ComposerPrimitive.Input
          className="w-full rounded border p-2 text-sm"
          aria-label="CLI 입력"
          placeholder="CLI에서 실행할 텍스트"
          submitMode="none"
          onChange={() => setConsent(false)}
          disabled={running || !engine}
        />
        <label className="flex gap-2 text-sm">
          <input
            type="checkbox"
            checked={consent}
            disabled={running || !engine}
            onChange={(e) => setConsent(e.target.checked)}
          />
          이번 입력의 외부 CLI 전송을 허용합니다.
        </label>
        {running ? (
          <ComposerPrimitive.Cancel asChild>
            <Button variant="outline" size="sm">
              실행 중지
            </Button>
          </ComposerPrimitive.Cancel>
        ) : (
          <ComposerPrimitive.Send asChild disabled={!consent || !engine}>
            <Button type="submit" size="sm" disabled={!consent || !engine}>
              CLI에 보내기
            </Button>
          </ComposerPrimitive.Send>
        )}
      </ComposerPrimitive.Root>
    </div>
  );
}
