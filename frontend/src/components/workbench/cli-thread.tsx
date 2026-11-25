"use client";

import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { HttpAgent, type Message } from "@ag-ui/client";
import {
  AssistantRuntimeProvider,
  ComposerPrimitive,
  ExportedMessageRepository,
  MessagePrimitive,
  ThreadPrimitive,
  useAuiState,
  type ThreadHistoryAdapter,
} from "@assistant-ui/react";
import { fromAgUiMessages, useAgUiRuntime } from "@assistant-ui/react-ag-ui";
import { MarkdownContent } from "@/components/chat/markdown-content";
import { ChatControls, type Effort } from "@/components/chat/chat-controls";
import { Button } from "@/components/ui/button";
import { cliEventStream } from "@/lib/cli-agui";
import {
  Notice,
  orderedRuntimes,
  safeLink,
  useWorkbenchData,
  type Doctor,
  type RuntimeInfo,
} from "./shared";

type CliMessage = { role: "user" | "assistant"; content: string };
type CreateRoom = (prompt: string, signal?: AbortSignal | null) => Promise<string>;
const EMPTY_HISTORY: CliMessage[] = [];
const markdownParts = { Text: ({ text }: { text: string }) => <MarkdownContent content={text} /> };

interface CliThreadProps {
  initialRoom: string | null;
  createRoom: CreateRoom;
  children: ReactNode;
}

export function CliThread({ initialRoom, createRoom, children }: CliThreadProps) {
  const [openedRoom] = useState(initialRoom);
  const doctor = useWorkbenchData<Doctor>("runtime/doctor");
  const history = useWorkbenchData<{ messages: CliMessage[] }>(
    openedRoom ? "runtime/rooms/" + openedRoom + "/cli-chat" : "",
    false,
    !!openedRoom,
  );
  const candidates = orderedRuntimes(doctor.data, "chat").filter(
    (r) => r.id === "claude" || r.id === "codex",
  );
  const historyError = openedRoom && history.error;
  if ((openedRoom && history.isPending) || historyError) {
    return (
      <div className="p-4" role="status">
        {children}
        {historyError ? (
          <>
            <Notice error={historyError} />
            <Button variant="outline" onClick={() => history.refetch()}>
              대화 기록 다시 읽기
            </Button>
          </>
        ) : (
          "대화 기록을 불러오는 중…"
        )}
      </div>
    );
  }
  return (
    <InteractiveThread
      initialRoom={openedRoom}
      createRoom={createRoom}
      history={history.data?.messages ?? EMPTY_HISTORY}
      engines={candidates}
      checking={doctor.isPending || doctor.isFetching}
      doctorError={doctor.error}
      refresh={() => doctor.refetch()}
    >
      {children}
    </InteractiveThread>
  );
}

function InteractiveThread({
  initialRoom,
  history,
  engines,
  createRoom,
  children,
  checking,
  doctorError,
  refresh,
}: CliThreadProps & {
  history: CliMessage[];
  engines: RuntimeInfo[];
  checking: boolean;
  doctorError: unknown;
  refresh: () => void;
}) {
  const activeRoom = useRef(initialRoom);
  const create = useRef(createRoom);
  create.current = createRoom;
  const [chosen, setChosen] = useState<string | null>(null);
  const [effort, setEffort] = useState<Effort>("medium");
  const [includeRecent, setIncludeRecent] = useState(false);
  const available = engines.filter((item) => item.available);
  const selected = chosen ?? available[0]?.id ?? "";
  const engine = available.some((item) => item.id === selected) ? selected : "";
  const [error, setError] = useState<Error | null>(null);
  const [permit, setPermit] = useState<{
    engine: string;
    effort: Effort;
    includeRecent: boolean;
  } | null>(null);
  const consent =
    !!engine &&
    permit?.engine === engine &&
    permit.effort === effort &&
    permit.includeRecent === includeRecent;
  const approved = useRef<typeof permit>(null);
  approved.current = consent ? permit : null;
  const agent = useMemo(
    () =>
      new HttpAgent({
        url: "/api/workbench/runtime/rooms",
        threadId: initialRoom ?? crypto.randomUUID(),
        fetch: async (url, init) => {
          const pick = approved.current;
          approved.current = null;
          setPermit(null);
          setError(null);
          if (!pick) throw new Error("이번 입력의 외부 CLI 전송을 허용해 주세요.");
          const run = JSON.parse(String(init.body));
          const last = run.messages.at(-1);
          if (last?.role !== "user" || typeof last.content !== "string" || !last.content.trim())
            throw new Error("텍스트 메시지를 입력하세요.");
          const room =
            activeRoom.current ?? (await create.current(last.content.trim(), init.signal));
          activeRoom.current = room;
          init.signal?.throwIfAborted();
          const res = await fetch(url + "/" + encodeURIComponent(room) + "/cli-chat", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal: init.signal,
            body: JSON.stringify({
              engine: pick.engine,
              effort: pick.effort,
              include_recent: pick.includeRecent,
              text: last.content,
              allow_external: true,
              protected: false,
            }),
          });
          if (!res.ok || !res.body) {
            const detail = await res.json().catch(() => null);
            throw new Error(
              typeof detail?.detail === "string" ? detail.detail : "CLI 연결에 실패했습니다.",
            );
          }
          return new Response(cliEventStream(res.body, run.threadId, run.runId), {
            headers: { "Content-Type": "text/event-stream" },
          });
        },
      }),
    [initialRoom],
  );
  useEffect(
    () => () => {
      approved.current = null;
      agent.abortRun();
    },
    [agent],
  );

  const [adapters] = useState(() => {
    const saved = history.map((m, i): Message => ({
      id: "history-" + i,
      role: m.role,
      content: m.content,
    }));
    const snapshot = ExportedMessageRepository.fromArray(fromAgUiMessages(saved));
    const adapter: ThreadHistoryAdapter = { load: async () => snapshot, append: async () => {} };
    return { history: adapter };
  });
  const runtime = useAgUiRuntime({ agent, adapters, onError: setError });
  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <ThreadPrimitive.Root className="flex min-h-0 flex-1 flex-col">
        <ThreadPrimitive.Viewport
          className="flex-1 space-y-4 overflow-y-auto px-4 py-5 sm:px-7"
          aria-live="polite"
        >
          {children}
          <ThreadPrimitive.Messages>
            {({ message }) => (
              <MessagePrimitive.Root
                className={
                  message.role === "user"
                    ? "bg-muted ml-auto w-fit max-w-[86%] rounded-2xl px-4 py-2.5"
                    : "max-w-prose px-1 py-2"
                }
              >
                <span className="sr-only">{message.role === "user" ? "나" : "에이전트"}</span>
                <div className="text-sm leading-relaxed break-words whitespace-pre-wrap">
                  <MessagePrimitive.Parts
                    components={message.role === "assistant" ? markdownParts : undefined}
                  />
                </div>
              </MessagePrimitive.Root>
            )}
          </ThreadPrimitive.Messages>
        </ThreadPrimitive.Viewport>
        <div className="mx-3 mb-3 space-y-2 sm:mx-6">
          <Notice error={doctorError || error} />
          {!engine && (
            <div className="rounded border p-3 text-sm" role="status">
              {checking ? (
                "설치된 CLI와 로그인 상태를 확인하고 있습니다…"
              ) : (
                <>
                  <p>이 컴퓨터에 Claude Code 또는 Codex를 설치하고 해당 계정으로 로그인하세요.</p>
                  {engines
                    .filter((r) => !r.available)
                    .map((r) => (
                      <p className="mt-1" key={r.id}>
                        {r.label} · {r.detail}{" "}
                        {safeLink(r.install_url) && (
                          <a
                            href={safeLink(r.install_url)}
                            target="_blank"
                            rel="noreferrer"
                            className="underline"
                          >
                            설치 안내
                          </a>
                        )}
                      </p>
                    ))}
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    className="mt-2"
                    onClick={refresh}
                  >
                    다시 점검
                  </Button>
                </>
              )}
            </div>
          )}
          <Composer
            engines={available}
            engine={engine}
            effort={effort}
            consent={consent}
            includeRecent={includeRecent}
            onRecent={(yes) => {
              setIncludeRecent(yes);
              setPermit(null);
            }}
            onConsent={(yes) => setPermit(yes ? { engine, effort, includeRecent } : null)}
            onEngine={(id) => {
              setChosen(id);
              setPermit(null);
            }}
            onEffort={(value) => {
              setEffort(value);
              setPermit(null);
            }}
          />
        </div>
      </ThreadPrimitive.Root>
    </AssistantRuntimeProvider>
  );
}

function Composer({
  engines,
  engine,
  effort,
  consent,
  includeRecent,
  onRecent,
  onConsent,
  onEngine,
  onEffort,
}: {
  engines: RuntimeInfo[];
  engine: string;
  effort: Effort;
  consent: boolean;
  includeRecent: boolean;
  onRecent: (yes: boolean) => void;
  onConsent: (yes: boolean) => void;
  onEngine: (id: string) => void;
  onEffort: (value: Effort) => void;
}) {
  const running = useAuiState((s) => s.thread.isRunning);
  return (
    <ComposerPrimitive.Root className="bg-card space-y-3 rounded-2xl border p-3.5">
      <ComposerPrimitive.Input
        className="w-full resize-none bg-transparent p-0.5 text-sm outline-none"
        aria-label="CLI 입력"
        placeholder="에이전트에게 보낼 메시지"
        submitMode={consent && engine ? "enter" : "none"}
        onChange={() => onConsent(false)}
        disabled={running}
      />
      <ChatControls
        engines={engines}
        engine={engine}
        effort={effort}
        disabled={running}
        onEngineChange={onEngine}
        onEffortChange={onEffort}
      />
      <label className="flex items-center gap-2 text-xs">
        <input
          type="checkbox"
          checked={includeRecent}
          disabled={running}
          onChange={(e) => onRecent(e.target.checked)}
        />
        이 방의 최근 CLI 대화 최대 3턴 포함
      </label>
      <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-2">
        <label className="flex items-center gap-2 text-xs">
          <input
            type="checkbox"
            checked={consent}
            disabled={running || !engine}
            onChange={(e) => onConsent(e.target.checked)}
          />
          {includeRecent
            ? "이번 입력과 최근 CLI 대화의 외부 전송을 허용합니다."
            : "이번 입력의 외부 CLI 전송을 허용합니다."}
        </label>
        {running ? (
          <ComposerPrimitive.Cancel asChild>
            <Button size="sm" variant="outline">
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
      </div>
      <p className="text-muted-foreground text-xs">
        전송할 텍스트에서 탐지한 개인정보는 기기에서 가립니다. 첨부 문서는 방 작업에서 검토하세요.
      </p>
    </ComposerPrimitive.Root>
  );
}
