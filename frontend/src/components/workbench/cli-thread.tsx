"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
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
import { cliEventStream, type CliStatus } from "@/lib/cli-agui";
import { PHASE_LABEL, settledPhase, type CliPhase } from "@/lib/cli-session";
import { useCliRunGuardStore } from "@/stores/cli-run-guard-store";
import {
  CliSessionView,
  useSessionFeed,
  type PanelMemory,
  type SessionTarget,
} from "./cli-session-panel";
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
  /** Shown in the session view as "<room> · 읽기 전용". */
  roomTitle?: string;
  children: ReactNode;
}

/** The runner name a response shows, independent of the doctor's longer labels. */
const RUNNER_LABEL: Record<string, string> = { claude: "Claude Code", codex: "Codex" };
const runnerLabel = (engine: string) => RUNNER_LABEL[engine] ?? engine;

/** Chat-side state of the latest attempt. `accepted` waits for the server's run id. */
type ChatPhase = "accepted" | CliPhase;
interface CurrentRun {
  room: string;
  run: string | null;
  engine: string;
  phase: ChatPhase;
  /** Local stop was requested but its result could not be read back. */
  unconfirmed?: boolean;
}
const LIVE: ReadonlySet<ChatPhase> = new Set(["accepted", "connecting", "running", "stopping"]);
/** Leaving or stopping now ends this attempt (saving included: the answer is not stored yet). */
const BUSY: ReadonlySet<ChatPhase> = new Set([...LIVE, "saving"]);

function chatLabel(run: CurrentRun) {
  if (run.phase === "accepted") return "요청을 보내는 중";
  if (run.unconfirmed) return "중지 요청 후 결과를 확인하지 못했습니다";
  if (run.phase === "running") return "실행 중";
  return PHASE_LABEL[run.phase];
}

export function CliThread({ initialRoom, createRoom, roomTitle, children }: CliThreadProps) {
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
      roomTitle={roomTitle}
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
  roomTitle,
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
  const [current, setCurrent] = useState<CurrentRun | null>(null);
  const track = useRef<(change: (run: CurrentRun) => CurrentRun | null) => void>(() => {});
  track.current = (change) => setCurrent((run) => (run ? change(run) : run));
  const draft = useRef<(text: string) => void>(() => {});
  const runKey = useRef<string | null>(null);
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
          const attempt = crypto.randomUUID();
          let issued: string | null = null;
          // Updates apply only while this attempt is still the one on screen.
          const update = (change: (run: CurrentRun) => CurrentRun) =>
            track.current((run) =>
              run.room === room && runKey.current === attempt ? change(run) : run,
            );
          runKey.current = attempt;
          setCurrent({ room, run: null, engine: pick.engine, phase: "accepted" });
          init.signal?.addEventListener("abort", () => {
            update((run) =>
              BUSY.has(run.phase) && run.phase !== "stopping" ? { ...run, phase: "stopping" } : run,
            );
            // The result of the stop comes from the server's feed; without a run id or a closed
            // phase in time, say that it could not be confirmed instead of guessing.
            const settle = (phase: CliPhase | null) =>
              update((run) =>
                run.phase !== "stopping"
                  ? run
                  : phase
                    ? { ...run, phase }
                    : { ...run, phase: "stopped", unconfirmed: true },
              );
            if (issued) void settledPhase(room, issued).then(settle);
            else settle(null);
          });
          const onStatus = (status: CliStatus) => {
            if (status.type === "start") issued = status.run;
            update((run) => {
              if (run.phase === "stopping") return run;
              switch (status.type) {
                case "start":
                  return { ...run, run: status.run, phase: "connecting" };
                case "text":
                  return { ...run, phase: "running" };
                case "saving":
                  return { ...run, phase: "saving" };
                case "done":
                  return { ...run, phase: "saved" };
                case "error":
                  return { ...run, phase: run.phase === "saving" ? "save_failed" : "failed" };
              }
            });
          };
          let res: Response;
          try {
            res = await fetch(url + "/" + encodeURIComponent(room) + "/cli-chat", {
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
          } catch (reason) {
            if (!init.signal?.aborted) update((run) => ({ ...run, phase: "failed" }));
            throw reason;
          }
          if (!res.ok || !res.body) {
            const detail = await res.json().catch(() => null);
            // Refused before the CLI started (install, login, version): keep the draft.
            update((run) => ({ ...run, phase: "failed" }));
            draft.current(last.content);
            throw new Error(
              typeof detail?.detail === "string" ? detail.detail : "CLI 연결에 실패했습니다.",
            );
          }
          return new Response(cliEventStream(res.body, run.threadId, run.runId, onStatus), {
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
  draft.current = (text) => {
    if (!runtime.thread.composer.getState().text) runtime.thread.composer.setText(text);
  };

  // Session view: one read-only panel for the latest attempt of this room.
  const [viewing, setViewing] = useState(false);
  const memory = useRef<PanelMemory>({ top: 0, follow: true, focus: null });
  const opener = useRef<HTMLButtonElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  const live = !!current && LIVE.has(current.phase);
  const busy = !!current && BUSY.has(current.phase);
  const target: SessionTarget | null = useMemo(
    () =>
      current?.run
        ? { room: current.room, run: current.run, engine: runnerLabel(current.engine) }
        : null,
    [current?.room, current?.run, current?.engine],
  );
  const feed = useSessionFeed(target, viewing && !!target);
  const canOpen = !!target && !!current && current.phase !== "accepted" && live;
  useEffect(() => setViewing(false), [current?.run]);
  const closeViewer = useCallback(() => {
    setViewing(false);
    memory.current = { top: 0, follow: true, focus: null };
    requestAnimationFrame(() => (opener.current ?? title.current)?.focus({ preventScroll: true }));
  }, []);

  // Leaving the room unmounts this thread and stops the attempt: ask first.
  const setBusy = useCliRunGuardStore((state) => state.setBusy);
  const pending = useCliRunGuardStore((state) => state.pending);
  const stay = useCliRunGuardStore((state) => state.stay);
  const take = useCliRunGuardStore((state) => state.take);
  const stayButton = useRef<HTMLButtonElement>(null);
  useEffect(() => setBusy(busy), [busy, setBusy]);
  useEffect(() => () => setBusy(false), [setBusy]);
  useEffect(() => {
    if (pending) stayButton.current?.focus();
  }, [pending]);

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
                    ? "bg-muted ml-auto w-fit max-w-[86%] rounded-lg px-3 py-2"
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
          {current && (
            <section
              aria-labelledby="cli-response-title"
              aria-live={viewing ? "off" : undefined}
              className="max-w-prose space-y-2 px-1"
            >
              <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
                <h2
                  id="cli-response-title"
                  ref={title}
                  tabIndex={-1}
                  className="text-body font-medium"
                >
                  {runnerLabel(current.engine)}
                </h2>
                <p className="text-meta text-muted-foreground">{chatLabel(current)}</p>
              </div>
              {canOpen && (
                <Button
                  ref={opener}
                  type="button"
                  variant="outline"
                  size="compact"
                  aria-controls="cli-session-panel"
                  aria-expanded={viewing}
                  onClick={() => setViewing(true)}
                >
                  {runnerLabel(current.engine)} 세션 보기
                </Button>
              )}
            </section>
          )}
        </ThreadPrimitive.Viewport>
        {viewing && target && (
          <CliSessionView
            target={target}
            roomTitle={roomTitle || "대화"}
            state={feed.state}
            error={feed.error}
            chatActive={live}
            onReconnect={feed.reconnect}
            onClose={closeViewer}
            memory={memory}
          />
        )}
        <div className="mx-3 mb-3 space-y-2 sm:mx-6">
          {pending && (
            <div className="bg-muted rounded-card space-y-2 border p-3 text-sm" role="alert">
              <p>다른 방으로 이동하면 이 실행의 연결이 종료됩니다.</p>
              <div className="flex flex-wrap gap-2">
                <Button
                  ref={stayButton}
                  type="button"
                  variant="outline"
                  size="decision"
                  onClick={() => {
                    stay();
                    title.current?.focus();
                  }}
                >
                  이 방에 머물기
                </Button>
                <Button
                  type="button"
                  variant="destructive"
                  size="decision"
                  onClick={() => {
                    runtime.thread.cancelRun();
                    take()?.();
                  }}
                >
                  실행을 중단하고 이동
                </Button>
              </div>
            </div>
          )}
          <Notice error={doctorError || error} />
          {current?.phase === "failed" && !current.run && engine && (
            <Button type="button" variant="outline" onClick={refresh}>
              실행 환경 점검
            </Button>
          )}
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
    <ComposerPrimitive.Root className="bg-card border-input rounded-dialog space-y-3 border p-3">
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
            <Button size="decision" variant="outline">
              실행 중지
            </Button>
          </ComposerPrimitive.Cancel>
        ) : (
          <ComposerPrimitive.Send asChild disabled={!consent || !engine}>
            <Button type="submit" size="decision" disabled={!consent || !engine}>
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
