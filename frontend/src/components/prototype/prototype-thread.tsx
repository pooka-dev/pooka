"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { createContext, useContext, useEffect, useMemo, useRef } from "react";
import { HttpAgent, type Message } from "@ag-ui/client";
import {
  AssistantRuntimeProvider,
  ComposerPrimitive,
  ExportedMessageRepository,
  MessagePrimitive,
  ThreadPrimitive,
  useAui,
  useAuiState,
  type ThreadHistoryAdapter,
  type ToolCallMessagePartProps,
} from "@assistant-ui/react";
import { fromAgUiMessages, useAgUiRuntime } from "@assistant-ui/react-ag-ui";
import { ArrowUp, Check, FileSpreadsheet, LockKeyhole, MessageSquare, Square, Workflow } from "lucide-react";

import { Button } from "@/components/ui/button";
import { APP_NAME } from "@/lib/constants";
import { DraftCard } from "./draft-card";
import { supplierDraft, type PrototypeRoom } from "./prototype-data";
import type { PrototypeRun } from "./schedule-panel";

type HistoryStore = Map<string, ExportedMessageRepository>;
type DraftControls = { approved: boolean; onApprove: () => void; onOpenSource: () => void };

const DraftControlsContext = createContext<DraftControls | null>(null);

const sampleMessages: Message[] = [
  {
    id: "supplier-question",
    role: "user",
    content: "거래처 포털의 최신 공지를 확인하고 현황표에 반영할 내용을 정리해줘.",
  },
  {
    id: "supplier-answer",
    role: "assistant",
    content: "한빛테크의 납품 일정이 변경됐습니다. 공지와 첨부 문서를 대조해 현황표의 셀 3개를 수정하는 초안을 준비했어요.",
    toolCalls: [{
      id: "supplier-diff",
      type: "function",
      function: { name: "propose_document_changes", arguments: JSON.stringify({ draftId: supplierDraft.id }) },
    }],
  },
  { id: "supplier-tool", role: "tool", toolCallId: "supplier-diff", content: JSON.stringify({ draftId: supplierDraft.id }) },
];

function createHistory(history: HistoryStore, roomId: string): ThreadHistoryAdapter {
  const initial = ExportedMessageRepository.fromArray(fromAgUiMessages(roomId === "suppliers" ? sampleMessages : []));

  function load() {
    return history.get(roomId) ?? initial;
  }

  async function append(item: ExportedMessageRepository["messages"][number]) {
    const current = load();
    history.set(roomId, {
      messages: [...current.messages.filter((previous) => previous.message.id !== item.message.id), item],
      headId: item.message.id,
    });
  }

  return { load: async () => load(), append, update: append };
}

function UserMessage() {
  return (
    <MessagePrimitive.Root className="flex justify-end pl-7">
      <div className="max-w-[88%] rounded-2xl rounded-br-md border border-[#36424a] bg-[#262f36] px-4 py-3 text-[13.5px] leading-6 text-[#eef1f5]">
        <MessagePrimitive.Parts />
      </div>
    </MessagePrimitive.Root>
  );
}

function SupplierDraftPart({ args, result, isError }: ToolCallMessagePartProps) {
  const controls = useContext(DraftControlsContext);
  if (!controls || isError || result == null || args.draftId !== supplierDraft.id) return null;

  return <DraftCard draft={supplierDraft} {...controls} />;
}

function AssistantMessage() {
  return (
    <MessagePrimitive.Root className="flex min-w-0 items-start gap-3.5">
      <span className="mt-0.5 grid size-8 shrink-0 place-items-center rounded-lg border border-[#3a574b] bg-[#273932] text-[#9ee8c0]">
        <Workflow aria-hidden="true" className="size-4" strokeWidth={2} />
      </span>
      <div className="min-w-0 flex-1 space-y-3">
        <p className="text-[13px] font-semibold text-[#eaf0f2]">{APP_NAME}</p>
        <div className="space-y-3 text-[13.5px] leading-6 text-[#dbe1e8]">
          <MessagePrimitive.Parts
            components={{
              tools: {
                by_name: {
                  propose_document_changes: SupplierDraftPart,
                },
              },
            }}
          />
        </div>
      </div>
    </MessagePrimitive.Root>
  );
}

function PrototypeComposer() {
  const ui = useWorkspaceText();
  const isRunning = useAuiState((state) => state.thread.isRunning);

  return (
    <footer className="shrink-0 px-4 pt-2 pb-4 sm:px-7 sm:pb-5">
      <div className="mx-auto max-w-[690px]">
        <ComposerPrimitive.Root className="rounded-xl border border-[#3a444c] bg-[#242b32] px-3.5 pt-2.5 pb-2 shadow-[0_8px_36px_rgba(0,0,0,.22)] transition-colors focus-within:border-[#65977f] sm:px-4">
          <ComposerPrimitive.Input
            aria-label={ui("메시지 입력")}
            placeholder={ui("자료에 대해 질문하거나 새 작업을 요청하세요…")}
            className="block min-h-[34px] max-h-36 w-full resize-none bg-transparent py-1.5 text-[13px] leading-5 text-[#eef1f5] outline-none placeholder:text-[#a3adba]"
          />
          <div className="flex h-8 items-center justify-between gap-3">
            <div className="flex min-w-0 items-center gap-1.5 text-[11px] text-[#a4adbb]">
              <LockKeyhole aria-hidden="true" className="size-3 shrink-0" />
              <span className="truncate">{ui("모의 에이전트")}</span>
            </div>
            {isRunning ? (
              <ComposerPrimitive.Cancel asChild>
                <Button type="button" size="icon-sm" aria-label={ui("응답 중지")} className="rounded-lg bg-[#404953] text-white hover:bg-[#535f69]">
                  <Square aria-hidden="true" className="size-3 fill-current" />
                </Button>
              </ComposerPrimitive.Cancel>
            ) : (
              <ComposerPrimitive.Send asChild>
                <Button type="submit" size="icon-sm" aria-label={ui("메시지 보내기")} className="rounded-lg bg-[#9ce3bf] text-[#153326] hover:bg-[#b4eed0] disabled:opacity-40">
                  <ArrowUp aria-hidden="true" className="size-4" strokeWidth={2.3} />
                </Button>
              </ComposerPrimitive.Send>
            )}
          </div>
        </ComposerPrimitive.Root>
      </div>
    </footer>
  );
}

function ThreadView({ room, ...draftControls }: { room: PrototypeRoom } & DraftControls) {
  const ui = useWorkspaceText();
  const hasMessages = useAuiState((state) => state.thread.messages.length > 0);
  const isRunning = useAuiState((state) => state.thread.isRunning);

  return (
    <ThreadPrimitive.Root className="flex min-h-0 flex-1 flex-col">
      <ThreadPrimitive.Viewport className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 sm:px-7">
        <div className="mx-auto w-full max-w-[690px] pt-7 pb-4 sm:pt-9">
          <div className="pb-5 sm:pb-6">
            <h1 className="text-[28px] leading-tight font-semibold tracking-[-0.055em] text-[#f1f4f8] sm:text-[34px]">{room.title}</h1>
            <p className="mt-2 text-[13px] leading-5 text-[#aeb8c5]">{room.description}</p>
          </div>

          {room.id === "suppliers" && (
            <div className="mb-5 flex flex-wrap items-center gap-2.5 border-y border-[#2b333b] py-2.5 text-[11px] text-[#a6b2c0]">
              <span className="flex items-center gap-1.5 font-medium text-[#a6e5c5]"><Check aria-hidden="true" className="size-3.5" />{ui("예약 실행 완료")}</span>
              <span>{ui("11월 25일 · 오전 9:00")}</span>
              <span className="ml-auto flex items-center gap-1.5"><FileSpreadsheet aria-hidden="true" className="size-3.5" />{ui("Excel 검토")}</span>
            </div>
          )}

          <div className="space-y-5" aria-live="polite">
            <DraftControlsContext.Provider value={draftControls}>
              <ThreadPrimitive.Messages>
                {({ message }) => message.role === "user" ? <UserMessage /> : <AssistantMessage />}
              </ThreadPrimitive.Messages>
            </DraftControlsContext.Provider>
            {!hasMessages && room.id !== "suppliers" && (
              <div className="mt-2 flex items-center gap-3 rounded-lg border border-dashed border-[#35404a] px-4 py-4 text-[13px] text-[#aab5c3]">
                <MessageSquare aria-hidden="true" className="size-4 text-[#8ee0b9]" />{ui("요청을 입력하거나 예약 패널에서 지금 실행하세요.")}
              </div>
            )}
            {isRunning && <p className="py-1 text-xs text-[#a6e5c5]">{ui("에이전트 응답 중…")}</p>}
          </div>
        </div>
      </ThreadPrimitive.Viewport>
      <PrototypeComposer />
    </ThreadPrimitive.Root>
  );
}

function RuntimeView({ children }: { children: (controls: { running: boolean; runNow: () => void }) => React.ReactNode }) {
  const ui = useWorkspaceText();
  const aui = useAui();
  const running = useAuiState((state) => state.thread.isRunning);
  return children({ running, runNow: () => aui.thread().append(ui("등록한 출처를 지금 확인해줘.")) });
}

export function PrototypeThread({ room, history, onRunChange, children }: {
  room: PrototypeRoom;
  history: HistoryStore;
  onRunChange: (roomId: string, run: PrototypeRun) => void;
  children: (controls: { running: boolean; runNow: () => void; thread: typeof ThreadView }) => React.ReactNode;
}) {
  const ui = useWorkspaceText();
  const agent = useMemo(() => new HttpAgent({
    url: "/api/prototype/agent",
    threadId: room.id,
    headers: { "x-prototype-room": room.id },
  }), [room.id]);
  const adapters = useMemo(() => ({ history: createHistory(history, room.id) }), [history, room.id]);
  const activeRun = useRef<PrototypeRun | null>(null);

  function finish(status: PrototypeRun["status"], summary: string) {
    if (activeRun.current) onRunChange(room.id, { ...activeRun.current, status, summary });
    activeRun.current = null;
  }

  useEffect(() => {
    const subscription = agent.subscribe({
      onRunStartedEvent({ event }) {
        const run = { id: event.runId, time: "방금 · 수동 실행", status: "running", summary: "등록된 자료를 확인하고 있습니다." } as const;
        activeRun.current = run;
        onRunChange(room.id, run);
      },
      onRunFinishedEvent() {
        const run = activeRun.current;
        if (!run) return;
        onRunChange(room.id, {
          ...run,
          status: "success",
          summary: room.id === "suppliers" ? "모의 실행에서 셀 3개 변경안을 제안했습니다." : "모의 응답을 채팅방에 기록했습니다.",
        });
        activeRun.current = null;
      },
    });
    return () => {
      subscription.unsubscribe();
      const run = activeRun.current;
      if (run) {
        activeRun.current = null;
        onRunChange(room.id, { ...run, status: "cancelled", summary: "채팅방을 이동해 실행을 중지했습니다." });
      }
      agent.abortRun();
    };
  }, [agent, onRunChange, room.id]);

  const runtime = useAgUiRuntime({
    agent,
    adapters,
    showThinking: false,
    onCancel: () => finish("cancelled", "사용자가 실행을 중지했습니다."),
    onError: () => finish("failed", ui("모의 에이전트 요청이 실패했습니다.")),
  });

  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <RuntimeView>{(controls) => children({ ...controls, thread: ThreadView })}</RuntimeView>
    </AssistantRuntimeProvider>
  );
}
