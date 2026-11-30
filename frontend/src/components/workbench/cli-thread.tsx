"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { HttpAgent, type Message } from "@ag-ui/client";
import { skipToken, useQuery } from "@tanstack/react-query";
import {
  AssistantRuntimeProvider,
  ComposerPrimitive,
  ExportedMessageRepository,
  ThreadPrimitive,
  useAuiState,
  type ThreadHistoryAdapter,
} from "@assistant-ui/react";
import { fromAgUiMessages, useAgUiRuntime } from "@assistant-ui/react-ag-ui";
import type { ChatMessage } from "@/types";
import { RoomTimeline } from "./room-timeline";
import layout from "@/components/chat/conversation-layout.module.css";
import { ChatControls } from "@/components/chat/chat-controls";
import { MessageList } from "@/components/chat/message-list";
import { Button } from "@/components/ui/button";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogDescription, AlertDialogFooter, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { cliEventStream, type CliQuestionData, type CliStatus } from "@/lib/cli-agui";
import {
  readCliChat,
  saveCliChatPreference,
  type CliChatPreference,
  type Effort,
} from "@/lib/cli-chat-preferences";
import { PHASE_LABEL, settledPhase, type CliPhase } from "@/lib/cli-session";
import { useAuthStore, useFilePreviewStore } from "@/stores";
import { useSourcesPanelStore } from "@/stores/sources-panel-store";
import { useCliRunGuardStore } from "@/stores/cli-run-guard-store";
import {
  CLI_TEXT_LIMIT,
  FULL_DRAFT_LIMIT,
  InputPlanReview,
  cliDestination,
  planCliInput,
  selectedInput,
  type InputDestination,
  type InitialInputPlan,
} from "./cli-input-plan";
import { CliFollowup } from "./cli-followup";
import { CliQuestion } from "./cli-question";
import { isScheduleComposerCandidate, ordinaryScheduleNotice, useScheduleComposer, useScheduleFallback } from "./schedule-proposal";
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

type CliMessage = { role: "user" | "assistant"; content: string; started_at?: string };
type CliTranscript = { messages: CliMessage[]; preferences?: CliChatPreference | null };
type Submission = InputDestination & {
  text: string;
  savePreference: boolean;
  selection?: { id: string; fragment: number };
  liveInput: boolean;
  original?: string;
  remainder?: string;
};
type CreateRoom = (prompt: string, signal?: AbortSignal | null) => Promise<string>;
const RECENT_LIMIT = 3;
const EMPTY_HISTORY: CliMessage[] = [];
const EMPTY_ROOM_MESSAGES: ChatMessage[] = [];

interface CliThreadProps {
  initialRoom: string | null;
  createRoom: CreateRoom;
  /** Shown in the session view as "<room> · 읽기 전용". */
  roomTitle?: string;
  detailOpen?: boolean;
  children?: ReactNode;
  savedMessages?: ChatMessage[];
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
  recovery?: { text: string; deliveryUnknown: boolean; detail?: string };
  followup?: boolean;
  question?: CliQuestionData;
}
const LIVE: ReadonlySet<ChatPhase> = new Set(["accepted", "connecting", "running", "stopping"]);
/** Leaving or stopping now ends this attempt (saving included: the answer is not stored yet). */
const BUSY: ReadonlySet<ChatPhase> = new Set([...LIVE, "saving"]);

function chatLabel(run: CurrentRun) {
  if (run.phase === "accepted") return "요청을 보내는 중";
  if (run.unconfirmed) return "중지 요청 후 결과를 확인하지 못했습니다";
  if (run.recovery?.deliveryUnknown) return "전송 또는 완료 확인 불가";
  if (run.phase === "running") return "실행 중";
  return PHASE_LABEL[run.phase];
}

export function CliThread({
  initialRoom,
  createRoom,
  roomTitle,
  detailOpen,
  children,
  savedMessages = EMPTY_ROOM_MESSAGES,
}: CliThreadProps) {
  const ui = useWorkspaceText();
  const [openedRoom] = useState(initialRoom);
  const doctor = useWorkbenchData<Doctor>("runtime/doctor");
  const userId = useAuthStore((state) => state.user?.id);
  const history = useQuery({
    queryKey: ["cli-transcript", userId, openedRoom],
    queryFn: openedRoom
      ? ({ signal }) => readCliChat<CliTranscript>(openedRoom, signal)
      : skipToken,
    staleTime: 0,
    gcTime: 0,
    retry: false,
  });
  const candidates = orderedRuntimes(doctor.data, "chat").filter(
    (r) => r.id === "claude" || r.id === "codex",
  );
  const historyError = openedRoom && !history.data && history.error;
  if ((openedRoom && history.isPending) || historyError) {
    return (
      <div className={`${layout.readingColumn} min-h-0 overflow-y-auto py-4`} role="status">
        {children}
        {savedMessages.length > 0 && <MessageList messages={savedMessages} />}
        {historyError ? (
          <>
            <Notice error={historyError} />
            <Button variant="outline" onClick={() => history.refetch()}>{ui("대화 기록 다시 읽기")}
            </Button>
          </>
        ) : (
          ui("대화 기록을 불러오는 중…")
        )}
      </div>
    );
  }
  return (
    <InteractiveThread
      initialRoom={openedRoom}
      createRoom={createRoom}
      roomTitle={roomTitle}
      detailOpen={detailOpen}
      savedMessages={savedMessages}
      history={history.data?.messages ?? EMPTY_HISTORY}
      initialPreference={history.data?.preferences ?? null}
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
  savedMessages = EMPTY_ROOM_MESSAGES,
  initialRoom,
  history,
  initialPreference,
  engines,
  createRoom,
  roomTitle,
  detailOpen,
  children,
  checking,
  doctorError,
  refresh,
}: CliThreadProps & {
  history: CliMessage[];
  initialPreference: CliChatPreference | null;
  engines: RuntimeInfo[];
  checking: boolean;
  doctorError: unknown;
  refresh: () => void;
}) {
  const ui = useWorkspaceText();
  const activeRoom = useRef(initialRoom);
  const create = useRef(createRoom);
  create.current = createRoom;
  const [preference, setPreference] = useState(initialPreference);
  const [includeRecent, setIncludeRecent] = useState(true);
  const historyTurns = Math.min(
    RECENT_LIMIT,
    history.filter((message) => message.role === "assistant").length,
  );
  const [recentTurns, setRecentTurns] = useState(historyTurns);
  useEffect(() => {
    setRecentTurns((turns) => Math.max(turns, historyTurns));
  }, [historyTurns]);
  const available = engines.filter((item) => item.available);
  const engine = preference?.engine ?? available[0]?.id ?? "";
  const runtimeChoice = available.find((item) => item.id === engine);
  const catalog = runtimeChoice?.models;
  const model = preference?.model ?? (catalog?.length
    ? (preference ? runtimeChoice?.legacy_model ?? runtimeChoice?.model : runtimeChoice?.model) ?? undefined
    : undefined);
  const selectedModel = catalog?.find((item) => item.id === model);
  const effort = preference?.effort ?? selectedModel?.default_effort ??
    (selectedModel?.efforts.includes("medium") ? "medium" : selectedModel?.efforts[0]) ?? "medium";
  const ready = !checking && !doctorError && !!runtimeChoice &&
    (!catalog?.length || selectedModel?.efforts.includes(effort) === true);
  const [error, setError] = useState<Error | null>(null);
  const [inputError, setInputError] = useState<Error | null>(null);
  const [preferenceError, setPreferenceError] = useState(false);
  const preferenceVersion = useRef(0);
  const persistPreference = useCallback((room: string, next: CliChatPreference) => {
    const version = ++preferenceVersion.current;
    setPreferenceError(false);
    void saveCliChatPreference(room, next).catch(() => {
      if (preferenceVersion.current === version) setPreferenceError(true);
    });
  }, []);
  function choosePreference(next: CliChatPreference) {
    setPreference(next);
    if (activeRoom.current) persistPreference(activeRoom.current, next);
  }
  const submitted = useRef<Submission | null>(null);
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
          const pick = submitted.current;
          submitted.current = null;
          setError(null);
          const run = JSON.parse(String(init.body));
          const last = run.messages.at(-1);
          if (last?.role !== "user" || typeof last.content !== "string" || !last.content.trim())
            throw new Error("텍스트 메시지를 입력하세요.");
          if (!pick || pick.text.trim() !== last.content.trim())
            throw new Error("실행기를 선택하고 메시지를 보내 주세요.");
          let room: string;
          try {
            room = activeRoom.current ?? (await create.current(last.content.trim(), init.signal));
          } catch (reason) {
            if (!init.signal?.aborted) draft.current(pick.original || last.content);
            throw reason;
          }
          activeRoom.current = room;
          init.signal?.throwIfAborted();
          if (pick.savePreference) {
            const next = { engine: pick.engine, effort: pick.effort, ...(pick.model ? { model: pick.model } : {}) };
            setPreference(next);
            persistPreference(room, next);
          }
          const attempt = crypto.randomUUID();
          let issued: string | null = null;
          let counted = false;
          const recordSavedTurn = () => {
            if (counted || runKey.current !== attempt) return;
            counted = true;
            if (pick.remainder) draft.current(pick.remainder);
            setRecentTurns((turns) => Math.min(RECENT_LIMIT, turns + 1));
          };
          // Updates apply only while this attempt is still the one on screen.
          const update = (change: (run: CurrentRun) => CurrentRun) =>
            track.current((run) =>
              run.room === room && runKey.current === attempt ? change(run) : run,
            );
          const recover = (deliveryUnknown: boolean, detail?: string) => ({
            text: pick.original || last.content,
            deliveryUnknown,
            detail,
          });
          runKey.current = attempt;
          setCurrent({ room, run: null, engine: pick.engine, phase: "accepted" });
          init.signal?.addEventListener("abort", () => {
            update((run) =>
              BUSY.has(run.phase) && run.phase !== "stopping" ? { ...run, phase: "stopping" } : run,
            );
            // The result of the stop comes from the server's feed; without a run id or a closed
            // phase in time, say that it could not be confirmed instead of guessing.
            const settle = (phase: CliPhase | null) => {
              if (phase === "saved") recordSavedTurn();
              else if (pick.original && runKey.current === attempt) draft.current(pick.original);
              update((run) =>
                run.phase !== "stopping"
                  ? run
                  : phase
                    ? { ...run, phase }
                    : { ...run, phase: "stopped", unconfirmed: true },
              );
            };
            if (issued) void settledPhase(room, issued).then(settle);
            else settle(null);
          });
          const onStatus = (status: CliStatus) => {
            if (status.type === "start") {
              issued = status.run;
              if (runKey.current === attempt && !init.signal?.aborted) setIncludeRecent(true);
            }
            if (status.type === "done") recordSavedTurn();
            if (status.type === "error" && pick.original && runKey.current === attempt)
              draft.current(pick.original);
            update((run) => {
              if (run.phase === "stopping") return run;
              switch (status.type) {
                case "start":
                  return {
                    ...run,
                    run: status.run,
                    phase: "connecting",
                    followup: status.followup,
                  };
                case "text":
                  return { ...run, phase: "running" };
                case "question":
                  return { ...run, phase: "running", question: status.question };
                case "question_cancelled":
                  return run.question?.id === status.id ? { ...run, question: undefined } : run;
                case "saving":
                  return { ...run, phase: "saving" };
                case "done":
                  return { ...run, phase: "saved" };
                case "error":
                  return {
                    ...run,
                    phase: run.phase === "saving" && !status.deliveryUnknown ? "save_failed" : "failed",
                    recovery: recover(status.deliveryUnknown, status.text),
                  };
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
                ...cliDestination(pick),
                text: pick.text,
                ...(pick.selection ? { selection: pick.selection } : {}),
                ...(pick.liveInput ? { live_input: true } : {}),
                allow_external: true,
                protected: false,
              }),
            });
          } catch (reason) {
            if (!init.signal?.aborted) {
              update((run) => ({ ...run, phase: "failed", recovery: recover(true) }));
              if (pick.original && runKey.current === attempt) draft.current(pick.original);
            }
            throw reason;
          }
          if (!res.ok || !res.body) {
            const detail = await res.json().catch(() => null);
            const message =
              res.status === 429
                ? "요청이 제한됐습니다. 실행기의 사용량과 계정 상태를 확인하세요."
                : typeof detail?.detail === "string"
                  ? detail.detail
                  : "CLI 연결에 실패했습니다.";
            const deliveryUnknown = res.ok || res.status === 502 || res.status === 504;
            update((run) => ({ ...run, phase: "failed", recovery: recover(deliveryUnknown, message) }));
            if (runKey.current === attempt) draft.current(pick.original || last.content);
            throw new Error(message);
          }
          return new Response(cliEventStream(res.body, run.threadId, run.runId, onStatus), {
            headers: { "Content-Type": "text/event-stream" },
          });
        },
      }),
    [initialRoom, persistPreference],
  );
  useEffect(
    () => () => {
      submitted.current = null;
      agent.abortRun();
    },
    [agent],
  );

  const [{ adapters, historyTimes }] = useState(() => {
    const saved = history.map((m, i): Message => ({
      id: "history-" + i,
      role: m.role,
      content: m.content,
    }));
    const snapshot = ExportedMessageRepository.fromArray(fromAgUiMessages(saved));
    const adapter: ThreadHistoryAdapter = { load: async () => snapshot, append: async () => {} };
    const historyTimes = new Map(
      saved.map((message, index) => {
        const start = history[index]?.started_at;
        return [message.id, start ? Date.parse(start) : null] as const;
      }),
    );
    return { adapters: { history: adapter }, historyTimes };
  });
  const runtime = useAgUiRuntime({ agent, adapters, onError: setError });
  draft.current = (text) => {
    if (!runtime.thread.composer.getState().text) runtime.thread.composer.setText(text);
  };

  const schedule = useScheduleComposer();
  const [plan, setPlan] = useState<InitialInputPlan | null>(null);
  const [preparing, setPreparing] = useState(false);
  const preparingNow = useRef(false);

  function send(
    text: string,
    destination: InputDestination,
    selection?: Submission["selection"],
    original?: string,
    remainder?: string,
  ) {
    const composer = runtime.thread.composer;
    composer.setText(text);
    submitted.current = {
      ...destination,
      text,
      selection,
      original,
      remainder,
      liveInput: available.some(
        (item) => item.id === destination.engine && item.live_input === true,
      ),
      savePreference: !activeRoom.current || !preference || preferenceError,
    };
    composer.send();
  }

  async function prepareInput(onOrdinary: () => void, explicitMessage?: string) {
    const composer = runtime.thread.composer;
    const source = composer.getState().text;
    if (!source.trim() || preparingNow.current || busy) return;
    if (explicitMessage !== undefined && explicitMessage !== source) return;
    preparingNow.current = true;
    setPreparing(true);
    setInputError(null);
    try {
      const length = Array.from(source).length;
      if (length > FULL_DRAFT_LIMIT)
        throw new Error("초안은 최대 32,000자까지 검사할 수 있습니다.");
      const ensureRoom = async () => {
        const room = activeRoom.current ?? (await create.current(source.slice(0, 80)));
        activeRoom.current = room;
        return room;
      };
      if (explicitMessage === undefined && isScheduleComposerCandidate(source)) {
        const intercepted = await schedule.intercept(source, ensureRoom, () => {
          if (composer.getState().text === source) composer.setText("");
        });
        if (!intercepted) onOrdinary();
        return;
      }
      if (composer.getState().text !== source || !ready) return;
      const destination = { engine, effort, model, recentLimit: includeRecent ? recentTurns : 0 };
      if (length <= CLI_TEXT_LIMIT) {
        send(source.trim(), destination, undefined, source);
        return;
      }
      const preview = await planCliInput(await ensureRoom(), source, destination);
      if (composer.getState().text === source) setPlan(preview);
    } catch (reason) {
      setInputError(reason instanceof Error ? reason : new Error("입력을 확인하지 못했습니다."));
    } finally {
      preparingNow.current = false;
      setPreparing(false);
    }
  }

  function confirmFragment(index: number) {
    if (
      !plan ||
      preparingNow.current ||
      !ready ||
      busy ||
      plan.source !== runtime.thread.composer.getState().text ||
      plan.engine !== engine ||
      plan.effort !== effort ||
      plan.model !== model ||
      plan.recentLimit !== (includeRecent ? recentTurns : 0)
    )
      return;
    const selected = selectedInput(plan, index);
    if (!selected) return;
    const { text, remainder } = selected;
    setPlan(null);
    send(text, plan, { id: plan.id, fragment: index }, plan.source, remainder);
  }

  // Session view: one read-only panel for the latest attempt of this room.
  const [viewing, setViewing] = useState(false);
  const memory = useRef<PanelMemory>({ top: 0, follow: true, focus: null });
  const opener = useRef<HTMLButtonElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  const viewport = useRef<HTMLDivElement>(null);
  const composerViewport = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const messages = viewport.current;
    const composer = composerViewport.current;
    if (!messages || !composer || typeof ResizeObserver === "undefined") return;
    // WebKit only reserves the gutter on the scrolling element with styled scrollbars.
    const alignComposer = () => {
      composer.style.paddingInlineEnd = `${Math.max(0, composer.clientWidth - messages.clientWidth)}px`;
    };
    alignComposer();
    const observer = new ResizeObserver(alignComposer);
    observer.observe(messages);
    observer.observe(composer);
    return () => observer.disconnect();
  }, []);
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
  const canOpen = !!target && !!current && (live || !!current.recovery);
  useEffect(() => setViewing(false), [current?.run]);
  useEffect(() => {
    if (detailOpen) setViewing(false);
  }, [detailOpen]);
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
  useLayoutEffect(() => setBusy(busy), [busy, setBusy]);
  useEffect(() => () => setBusy(false), [setBusy]);

  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <ThreadPrimitive.Root className="flex min-h-0 min-w-0 flex-1 flex-col">
        <ThreadPrimitive.Viewport
          ref={viewport}
          role="region"
          aria-label={ui("채팅 메시지")}
          tabIndex={0}
          scrollToBottomOnRunStart={false}
          className={`${layout.scrollGutter} focus-visible:outline-ring min-h-0 min-w-0 flex-1 overflow-y-auto py-4 focus-visible:outline-2 focus-visible:-outline-offset-2`}
        >
          <div data-reading-column="messages" className={`${layout.readingColumn} space-y-4`}>
            {children}
            <RoomTimeline saved={savedMessages} historyTimes={historyTimes} />
            {current && (
              <section aria-labelledby="cli-response-title" className="max-w-prose space-y-2 px-1">
                <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
                  <h2
                    id="cli-response-title"
                    ref={title}
                    tabIndex={-1}
                    className="text-body font-medium"
                  >
                    {runnerLabel(current.engine)}
                  </h2>
                  <p className="text-meta text-muted-foreground wrap-anywhere">
                    {ui(chatLabel(current))}
                  </p>
                </div>
                {canOpen && (
                  <Button
                    ref={opener}
                    type="button"
                    variant="outline"
                    size="compact"
                    aria-controls="cli-session-panel"
                    aria-expanded={viewing}
                    onClick={() => {
                      useFilePreviewStore.getState().guard(() => {
                        useFilePreviewStore.getState().reset();
                        useSourcesPanelStore.getState().close();
                        setViewing(true);
                      });
                    }}
                  >
                    {ui("{0} 세션 보기", [runnerLabel(current.engine)])}
                  </Button>
                )}
              </section>
            )}
          </div>
        </ThreadPrimitive.Viewport>
        <p className="sr-only" role="status" aria-atomic="true">
          {current && !viewing ? `${runnerLabel(current.engine)} · ${ui(chatLabel(current))}` : ""}
        </p>
        {viewing && target && (
          <CliSessionView
            target={target}
            roomTitle={roomTitle || ui("대화")}
            state={feed.state}
            error={feed.error}
            chatActive={live}
            onReconnect={feed.reconnect}
            onClose={closeViewer}
            memory={memory}
          />
        )}
        <div ref={composerViewport} className={`${layout.scrollGutter} max-h-full shrink-0 overflow-y-auto`}>
          <div data-reading-column="composer" className={`${layout.readingColumn} mb-3 min-w-0 space-y-2`}>
            <ThreadPrimitive.ScrollToBottom
              asChild
              behavior="instant"
              onClick={() => viewport.current?.focus({ preventScroll: true })}
            >
              <Button size="compact" variant="outline" className="mx-auto flex disabled:hidden">{ui("최신 메시지로 이동")}
              </Button>
            </ThreadPrimitive.ScrollToBottom>
            <AlertDialog open={!!pending} onOpenChange={(open) => {
              if (!open) stay();
            }}>
              <AlertDialogContent onCloseAutoFocus={(event) => {
                event.preventDefault();
                const current = title.current;
                const target = current?.getClientRects().length
                  ? current
                  : document.querySelector<HTMLElement>("[data-schedule-heading]");
                target?.focus({ preventScroll: true });
              }}>
                <AlertDialogTitle>{ui("실행을 중단하고 이동")}</AlertDialogTitle>
                <AlertDialogDescription>{ui("이 채팅을 나가면 실행 연결이 종료됩니다.")}</AlertDialogDescription>
                <AlertDialogFooter>
                  <AlertDialogCancel>{ui("이 방에 머물기")}</AlertDialogCancel>
                  <AlertDialogAction onClick={() => {
                    const navigate = take();
                    runtime.thread.cancelRun();
                    navigate?.();
                  }}>{ui("실행을 중단하고 이동")}</AlertDialogAction>
                </AlertDialogFooter>
              </AlertDialogContent>
            </AlertDialog>
            <Notice error={inputError || doctorError || (current?.recovery ? null : error)} />
            {current?.recovery && (
              <section role="alert" className="bg-card rounded-card text-body space-y-2 border p-3">
                <p className="font-medium">
                  {current.recovery.deliveryUnknown
                    ? ui("전송 또는 완료 여부를 확인하지 못했습니다")
                    : current.phase === "save_failed" ? ui("응답을 저장하지 못했습니다") : ui("실행을 완료하지 못했습니다")}
                </p>
                {current.recovery.detail && <p className="wrap-anywhere">{ui(current.recovery.detail)}</p>}
                {current.recovery.deliveryUnknown && (
                  <p>{ui("다시 보내기 전에 이 방에 저장된 응답과 마지막 실행 상태를 확인하세요.")}</p>
                )}
                <Button type="button" size="sm" variant="outline" onClick={() => {
                  draft.current(current.recovery!.text);
                  document.getElementById("cli-message-input")?.focus();
                }}>{ui("초안으로 돌아가기")}</Button>
              </section>
            )}
            {current?.phase === "failed" && !current.run && engine && (
              <Button type="button" variant="outline" onClick={refresh}>{ui("실행 환경 점검")}
              </Button>
            )}
            {!ready && (
              <div className="text-meta text-muted-foreground px-2 py-1 wrap-anywhere" role="status">
                {checking ? (
                  ui("설치된 CLI와 로그인 상태를 확인하고 있습니다…")
                ) : (
                  <>
                    <p>
                      {doctorError
                        ? ui("실행 환경을 확인하지 못했습니다.")
                        : engine
                          ? ui("{0}를 사용할 수 없습니다.", [runnerLabel(engine)])
                          : ui("이 컴퓨터에 Claude Code 또는 Codex를 설치하고 해당 계정으로 로그인하세요.")}
                    </p>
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
                              className="text-link focus-visible:outline-ring underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-offset-2"
                            >{ui("설치 안내")}
                            </a>
                          )}
                        </p>
                      ))}
                    <Button
                      type="button"
                      size="compact"
                      variant="ghost"
                      className="mt-1"
                      onClick={refresh}
                    >{ui("다시 점검")}
                    </Button>
                  </>
                )}
              </div>
            )}
            {preferenceError && (
              <p className="text-status-danger text-meta" role="status">{ui("이 방의 실행기 설정을 저장하지 못했습니다.")}
              </p>
            )}
            {schedule.card}
            {current?.run && current.question && (busy || current.phase === "failed") && (
              <CliQuestion
                key={current.question.id}
                question={current.question}
                endpoint={`/api/workbench/runtime/rooms/${current.room}/cli-runs/${current.run}/answer`}
                disabled={!live || current.phase === "stopping"}
                onAnswer={() =>
                  setCurrent((value) =>
                    value?.run === current.run && value.question?.id === current.question?.id
                      ? { ...value, question: undefined }
                      : value,
                  )
                }
              />
            )}
            {current?.run && current.followup && (
              <CliFollowup
                engineLabel={runnerLabel(current.engine)}
                key={current.run}
                endpoint={`/api/workbench/runtime/rooms/${current.room}/cli-runs/${current.run}/input`}
                onSchedule={(text, clearConfirmedInput) =>
                  schedule.intercept(text, async () => current.room, clearConfirmedInput)
                }
                disabled={
                  !!current.question ||
                  (current.phase !== "running" && current.phase !== "connecting")
                }
                finished={!live}
                onMoveDraft={(text) => {
                  const composer = runtime.thread.composer;
                  const existing = composer.getState().text;
                  composer.setText([existing, text].filter(Boolean).join("\n"));
                }}
              />
            )}
            <Composer
              engines={available}
              engine={engine}
              model={model}
              effort={effort}
              ready={ready}
              checking={checking}
              busy={busy}
              recentTurns={recentTurns}
              includeRecent={includeRecent}
              onRecent={setIncludeRecent}
              onEngine={(id) => {
                const next = available.find((item) => item.id === id);
                const item = next?.models?.find((entry) => entry.default);
                choosePreference({ engine: id, model: item?.id, effort: item?.default_effort ?? item?.efforts[0] ?? effort });
              }}
              onModel={(id) => {
                const item = catalog?.find((entry) => entry.id === id);
                if (item) choosePreference({ engine, model: id,
                  effort: item.efforts.includes(effort) ? effort : item.default_effort ?? item.efforts[0] ?? effort });
              }}
              onEffort={(value) => choosePreference({ engine, model, effort: value })}
              preparing={preparing}
              plan={plan}
              onClosePlan={() => setPlan(null)}
              onConfirmFragment={confirmFragment}
              onSubmit={prepareInput}
            />
          </div>
        </div>
      </ThreadPrimitive.Root>
    </AssistantRuntimeProvider>
  );
}

function Composer({
  engines,
  engine,
  model,
  effort,
  ready,
  checking,
  busy,
  recentTurns,
  includeRecent,
  onRecent,
  onEngine,
  onModel,
  onEffort,
  preparing,
  plan,
  onClosePlan,
  onConfirmFragment,
  onSubmit,
}: {
  engines: RuntimeInfo[];
  engine: string;
  model?: string;
  effort: Effort;
  ready: boolean;
  checking: boolean;
  busy: boolean;
  recentTurns: number;
  includeRecent: boolean;
  onRecent: (yes: boolean) => void;
  onEngine: (id: string) => void;
  onModel: (id: string) => void;
  onEffort: (value: Effort) => void;
  preparing: boolean;
  plan: InitialInputPlan | null;
  onClosePlan: () => void;
  onConfirmFragment: (index: number) => void;
  onSubmit: (onOrdinary: () => void, explicitMessage?: string) => Promise<void>;
}) {
  const ui = useWorkspaceText();
  const running = useAuiState((s) => s.thread.isRunning);
  const text = useAuiState((s) => s.composer.text);
  const canSend = useAuiState((s) => s.composer.canSend) && !!text.trim();
  const fallback = useScheduleFallback(text);
  const localSchedule = isScheduleComposerCandidate(text) && !fallback.ordinary;
  const readyToSend = ready || localSchedule;
  const review =
    plan?.source === text &&
    plan.engine === engine &&
    plan.effort === effort &&
    plan.model === model &&
    plan.recentLimit === (includeRecent ? recentTurns : 0) &&
    ready &&
    !busy
      ? plan
      : null;
  const label = engine ? runnerLabel(engine) : "";
  const selectedEngine = engines.find((item) => item.id === engine);
  return (
    <div className="grid gap-1">
      <ComposerPrimitive.Root
        className={`${layout.composer} rounded-dialog grid min-w-0 gap-1 border p-2`}
        onSubmit={(event) => {
          event.preventDefault();
          if (
            !fallback.ordinary &&
            readyToSend &&
            canSend &&
            !running &&
            !busy &&
            !preparing &&
            !review
          )
            void onSubmit(fallback.onOrdinary());
        }}
      >
        <ComposerPrimitive.Input
          id="cli-message-input"
          className="text-chat-content focus-visible:outline-ring min-h-10 max-h-36 w-full min-w-0 resize-none rounded-md bg-transparent px-2 py-2 focus-visible:outline-2 focus-visible:-outline-offset-2"
          aria-label={ui("CLI 입력")}
          aria-describedby="cli-composer-scope"
          cancelOnEscape={false}
          placeholder={ui("에이전트에게 보낼 메시지")}
          submitMode={
            !fallback.ordinary && readyToSend && !busy && !preparing && !review ? "enter" : "none"
          }
          disabled={running}
        />
        {review && (
          <InputPlanReview
            key={review.id}
            plan={review}
            label={label}
            onClose={onClosePlan}
            onConfirm={onConfirmFragment}
          />
        )}
        <div className="flex min-w-0 flex-wrap items-center justify-between gap-2 px-1 pb-1">
          <ChatControls
            engines={engines}
            engine={engine}
            engineLabel={label}
            model={model}
            onModelChange={onModel}
            effort={effort}
            disabled={running || checking || preparing}
            onEngineChange={onEngine}
            onEffortChange={onEffort}
            recent={recentTurns > 0 ? {
              turns: recentTurns, included: includeRecent, disabled: running || preparing, onChange: onRecent,
            } : undefined}
          />
          {running ? (
            <ComposerPrimitive.Cancel asChild>
              <Button size="decision" variant="outline">{ui("실행 중지")}
              </Button>
            </ComposerPrimitive.Cancel>
          ) : !review ? (
            <Button
              type={fallback.ordinary ? "button" : "submit"}
              onClick={
                fallback.ordinary ? () => void onSubmit(fallback.onOrdinary(), text) : undefined
              }
              size="decision"
              disabled={!readyToSend || !canSend || busy || preparing}
            >
              {preparing
                ? ui("입력 확인 중…")
                : fallback.ordinary
                  ? ui("{0}로 일반 메시지 보내기", [label || "CLI"])
                  : localSchedule
                    ? ui("예약 제안 보기")
                    : label
                      ? ui("{0}로 보내기", [label])
                      : ui("CLI에 보내기")}
            </Button>
          ) : null}
        </div>
      </ComposerPrimitive.Root>
      {fallback.ordinary && (
        <p role="status" className="text-meta px-2">
          {ordinaryScheduleNotice}
        </p>
      )}
      <p
        id="cli-composer-scope"
        className="text-meta text-muted-foreground px-2 pb-1 wrap-anywhere"
      >
        {localSchedule ? (
          ui("POOKA에서 예약 요청을 확인합니다.")
        ) : (
          <>
            {selectedEngine?.location === "external" &&
              ui("외부 추론{0} · 탐지한 개인정보를 이 기기에서 가명으로 바꿔 보냅니다.", [model ?? selectedEngine.model ? ` · ${model ?? selectedEngine.model}` : ""])}
          </>
        )}
      </p>
    </div>
  );
}
