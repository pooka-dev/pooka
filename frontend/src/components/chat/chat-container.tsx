"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { MouseEvent, ReactNode } from "react";
import dynamic from "next/dynamic";
import { FileSpreadsheet, FolderOpen, PanelLeft } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useConversations } from "@/hooks";
import { useSavedRoomMessages } from "./saved-room-messages";
import {
  useChatSidebarStore,
  useChatStore,
  useCliRunGuardStore,
  useConversationStore,
  useFilePreviewStore,
} from "@/stores";
import { useSourcesPanelStore } from "@/stores/sources-panel-store";
import { A2uiHostProvider } from "@/components/a2ui";
import { CliThread } from "@/components/workbench/cli-thread";
import { MissedSchedules, useMissedSchedules } from "@/components/workbench/missed-schedules";
import { SessionDockContext, useDetailWidth } from "@/components/workbench/session-dock";
import { FilePreviewPanel } from "./file-preview-panel";
import { SourcesPanel } from "./sources-panel";
import { ChatEmptyState } from "./chat-empty-state";
import styles from "./conversation-layout.module.css";
import { useWorkspaceViewStore } from "@/stores/workspace-view-store";
import { Attention, type AttentionItem } from "@/components/workbench/attention";
import { roomPath, useWorkbenchData, type DocumentRun } from "@/components/workbench/shared";

const RoomWorkbench = dynamic(() =>
  import("@/components/workbench/room-workbench").then((mod) => mod.RoomWorkbench),
);
const ScriptedDemoThread = dynamic(() =>
  import("./scripted-demo-thread").then((mod) => mod.ScriptedDemoThread),
);

export function ChatContainer({
  sidebar,
  scriptedDemo = false,
}: {
  sidebar: ReactNode;
  scriptedDemo?: boolean;
}) {
  const ui = useWorkspaceText();
  const {
    currentConversationId,
    currentMessages,
    isLoading,
    conversations,
    createConversation,
    selectConversation,
    openConversationAfterLoad,
  } = useConversations();
  // Keep the new thread mounted while its first turn acquires a permanent room ID.
  const draft = useRef({ generation: 0, adoptedRoom: "" });
  const key =
    currentConversationId === null
      ? "draft-" + draft.current.generation
      : currentConversationId === draft.current.adoptedRoom
        ? "draft-" + (draft.current.generation - 1)
        : currentConversationId;

  const readingWidth = useWorkspaceViewStore((state) => state.readingWidth);
  const missed = useMissedSchedules();
  const [startupFinished, setStartupFinished] = useState(false);
  const [dismissedRules, setDismissedRules] = useState<string[]>([]);
  const checkingSchedules = !startupFinished && !missed.data;
  const startupReview = !startupFinished && Boolean(missed.data?.length);
  const showReviewDialog =
    startupFinished &&
    (missed.data?.some(({ rule_id }) => !dismissedRules.includes(rule_id)) ?? false);
  const chatHeading = useRef<HTMLHeadingElement>(null);
  const showedStartupReview = useRef(false);
  const [workbenchOpen, setWorkbenchOpen] = useState(false);
  const [attentionTarget, setAttentionTarget] = useState<AttentionItem>();
  const [approvedTarget, setApprovedTarget] = useState<string>();
  const workbenchOpener = useRef<HTMLButtonElement>(null);
  const headerWorkbenchButton = useRef<HTMLButtonElement>(null);
  const approved = useWorkbenchData<DocumentRun[]>(
    roomPath(currentConversationId ?? "") + "/documents/runs?current_only=true&limit=100",
    false,
    !!currentConversationId,
  );

  function openWorkbench(event: MouseEvent<HTMLButtonElement>) {
    workbenchOpener.current = event.currentTarget;
    setAttentionTarget(undefined);
    setApprovedTarget(undefined);
    setWorkbenchOpen(true);
  }

  function openAttention(item: AttentionItem, stay: (message?: string) => void) {
    const open = async () => {
      if (item.room_id !== currentConversationId && !(await openConversationAfterLoad(item.room_id))) {
        stay("이 채팅방을 더 이상 열 수 없습니다.");
        return;
      }
      workbenchOpener.current = document.activeElement instanceof HTMLButtonElement ? document.activeElement : null;
      setApprovedTarget(undefined);
      setAttentionTarget(item);
      setWorkbenchOpen(true);
    };
    if (item.room_id === currentConversationId) void open();
    else useCliRunGuardStore.getState().guard(() => void open(), stay);
  }

  function restoreWorkbenchFocus(event: Event) {
    event.preventDefault();
    const opener = workbenchOpener.current;
    (opener?.isConnected ? opener : headerWorkbenchButton.current)?.focus();
  }

  useEffect(() => {
    if (!missed.data) return;
    const rows = missed.data;
    if (!rows.length) setStartupFinished(true);
    setDismissedRules((current) => {
      const remaining = current.filter((id) => rows.some(({ rule_id }) => rule_id === id));
      return remaining.length === current.length ? current : remaining;
    });
  }, [missed.data]);

  useLayoutEffect(() => {
    if (startupReview) {
      showedStartupReview.current = true;
    } else if (showedStartupReview.current && !checkingSchedules) {
      showedStartupReview.current = false;
      chatHeading.current?.focus();
    }
  }, [checkingSchedules, startupReview]);

  function dismissMissedSchedules() {
    setDismissedRules(missed.data?.map(({ rule_id }) => rule_id) ?? []);
    setStartupFinished(true);
  }

  const openRoomList = useChatSidebarStore((state) => state.open);
  const detailOpen = useFilePreviewStore((state) => !!state.file);
  const sourcesOpen = useSourcesPanelStore((state) => state.isOpen);
  useLayoutEffect(() => {
    useFilePreviewStore.getState().close();
    useSourcesPanelStore.getState().close();
  }, [key]);

  const createRoom = useCallback(
    async (prompt: string, signal?: AbortSignal | null) => {
      signal?.throwIfAborted();
      if (useConversationStore.getState().currentConversationId) {
        throw new Error("채팅방이 바뀌었습니다. 현재 방에서 다시 보내 주세요.");
      }
      const room = await createConversation(prompt.slice(0, 60));
      if (!room) throw new Error("새 채팅방을 만들지 못했습니다.");
      signal?.throwIfAborted();
      if (useConversationStore.getState().currentConversationId) {
        throw new Error("채팅방이 바뀌었습니다. 현재 방에서 다시 보내 주세요.");
      }
      draft.current = { generation: draft.current.generation + 1, adoptedRoom: room.id };
      void selectConversation(room.id);
      return room.id;
    },
    [createConversation, selectConversation],
  );

  const saved = useSavedRoomMessages(currentConversationId, currentMessages);
  const demoMessages = useChatStore((state) => (scriptedDemo ? state.messages : null));
  const workbenchMessages =
    demoMessages?.filter((message) => message.conversationId === currentConversationId) ?? saved;
  const latestApproved = approved.data?.find((run) => run.is_current && run.status === "APPROVED");
  const documentEntry = !currentConversationId ? (
    <ChatEmptyState onOpenWorkbench={openWorkbench} />
  ) : latestApproved && (
    <div className="bg-card rounded-card flex min-w-0 flex-wrap items-center gap-2 border p-3">
      <FileSpreadsheet className="size-4 shrink-0" aria-hidden="true" />
      <p className="text-body min-w-0 flex-1 wrap-anywhere">
        {ui("{0} · 확정본 {1}", [latestApproved.workbook_filename, latestApproved.id.slice(0, 8)])}
      </p>
      <Button type="button" variant="outline" size="sm" aria-haspopup="dialog"
        onClick={(event) => {
          workbenchOpener.current = event.currentTarget;
          setAttentionTarget(undefined);
          setApprovedTarget(latestApproved.id);
          setWorkbenchOpen(true);
        }}>{ui("채팅의 확정본 보기")}
      </Button>
    </div>
  );
  const title = conversations.find((c) => c.id === currentConversationId)?.title;
  // The CLI session view docks here when the chat and the panel both fit.
  const row = useRef<HTMLDivElement>(null);
  const { width, wide } = useDetailWidth(row);
  const [dock, setDock] = useState<HTMLDivElement | null>(null);
  const dockValue = useMemo(
    () => ({ node: dock, wide, availableWidth: width }),
    [dock, wide, width],
  );
  return (
    <>
      {!startupReview && !checkingSchedules && sidebar}
      <div className="min-w-0 flex-1">
        <A2uiHostProvider value={{ conversationId: currentConversationId }}>
          <SessionDockContext.Provider value={dockValue}>
            <div ref={row} className="flex h-full min-h-0">
              <MissedSchedules
                missed={missed}
                startup={startupReview}
                open={showReviewDialog}
                onDismiss={dismissMissedSchedules}
                onOpenRoom={(roomId) =>
                  useCliRunGuardStore.getState().guard(() => void selectConversation(roomId))
                }
                onRestoreFocus={() => chatHeading.current?.focus()}
              />
              {checkingSchedules && (
                <div role="status" className="text-body space-y-3 p-4">
                  <p>
                    {missed.isError
                      ? ui("놓친 예약을 확인하지 못했습니다.")
                      : ui("놓친 예약을 확인하고 있습니다…")}
                  </p>
                  {missed.isError && (
                    <div className="flex flex-wrap gap-2">
                      <Button size="sm" variant="outline" onClick={() => void missed.refetch()}>{ui("다시 확인")}</Button>
                      <Button size="sm" variant="outline" onClick={() => setStartupFinished(true)}>{ui("채팅 먼저 열기")}</Button>
                    </div>
                  )}
                </div>
              )}
              {!startupReview && !checkingSchedules && (
                <>
                  <section
                    aria-label={ui("에이전트 대화")}
                    data-reading-width={readingWidth}
                    className={`${styles.readingRegion} flex min-h-0 min-w-0 flex-1 flex-col`}
                  >
                    <header className="workspace-toolbar flex shrink-0 items-center justify-between gap-2 px-4">
                      <div className="flex min-w-0 items-center gap-2">
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon-sm"
                          className={`${styles.listOpener} shrink-0 pointer-coarse:size-11`}
                          data-room-list-opener
                          aria-label={ui("채팅방 목록 열기")}
                          aria-haspopup="dialog"
                          onClick={openRoomList}
                        >
                          <PanelLeft aria-hidden="true" />
                        </Button>
                        <h1
                          data-chat-room-heading
                          ref={chatHeading}
                          tabIndex={-1}
                          className="text-title min-w-0 truncate"
                          title={title}
                        >
                          {title || (currentConversationId ? ui("대화") : ui("새 대화"))}
                        </h1>
                      </div>
                      <div className="flex shrink-0 items-center gap-2">
                        <Attention onChoose={openAttention} />
                        {missed.isError && (
                          <Button type="button" size="sm" variant="ghost" onClick={() => void missed.refetch()}>{ui("예약 조회 다시 하기")}
                          </Button>
                        )}
                        {!!missed.data?.length && (
                          <Button
                            type="button"
                            size="sm"
                            variant="ghost"
                            onClick={() => setDismissedRules([])}
                          >{ui("놓친 예약")}
                          </Button>
                        )}
                        <Button
                          ref={headerWorkbenchButton}
                          type="button"
                          variant="outline"
                          size="sm"
                          className="shrink-0"
                          aria-haspopup="dialog"
                          onClick={openWorkbench}
                        >
                          <FolderOpen aria-hidden="true" />{ui("방 작업")}
                        </Button>
                      </div>
                    </header>
                    {scriptedDemo ? (
                      <ScriptedDemoThread>{documentEntry}</ScriptedDemoThread>
                    ) : (
                      <CliThread
                        key={key}
                        initialRoom={currentConversationId}
                        createRoom={createRoom}
                        roomTitle={title || (currentConversationId ? ui("대화") : ui("새 대화"))}
                        detailOpen={detailOpen || sourcesOpen}
                        savedMessages={saved}
                      >
                        {documentEntry}
                      </CliThread>
                    )}
                  </section>
                  <RoomWorkbench
                    target={attentionTarget}
                    approvedRunId={approvedTarget}
                    busy={isLoading}
                    files={workbenchMessages.flatMap((message) => message.files ?? [])}
                    open={workbenchOpen}
                    onOpenChange={(open) => {
                      setWorkbenchOpen(open);
                      if (!open && currentConversationId) void approved.refetch();
                    }}
                    onCloseAutoFocus={restoreWorkbenchFocus}
                  />
                  <div ref={setDock} className="contents" />
                  <FilePreviewPanel />
                  <SourcesPanel />
                </>
              )}
            </div>
          </SessionDockContext.Provider>
        </A2uiHostProvider>
      </div>
    </>
  );
}
