"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { MouseEvent } from "react";
import dynamic from "next/dynamic";
import { FileSpreadsheet, PanelRight } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { ControlTooltip } from "@/components/ui/tooltip";
import { useConversations } from "@/hooks";
import { useSavedRoomMessages } from "./saved-room-messages";
import {
  useChatSidebarStore,
  useAuthStore,
  useChatStore,
  useCliRunGuardStore,
  useConversationStore,
  useFilePreviewStore,
} from "@/stores";
import { useSourcesPanelStore } from "@/stores/sources-panel-store";
import { A2uiHostProvider } from "@/components/a2ui";
import { CliThread } from "@/components/workbench/cli-thread";
import { createCliQueueMemory } from "@/components/workbench/cli-message-queue";
import { MissedSchedules, useMissedSchedules } from "@/components/workbench/missed-schedules";
import { FilePreviewPanel } from "./file-preview-panel";
import { WorkspaceFiles } from "./workspace-files";
import { SourcesPanel } from "./sources-panel";
import { ChatEmptyState } from "./chat-empty-state";
import { ConversationSidebar } from "./conversation-sidebar";
import { PaneDivider } from "./pane-divider";
import { useWorkspacePanels, type WorkspacePane } from "./workspace-panels";
import { RoomListToggle } from "./room-list-toggle";
import { WorkspaceBackButton } from "./workspace-back-button";
import { useChatHistory } from "./use-chat-history";
import { AppearanceSettingsButton } from "@/components/settings/appearance-settings-button";
import { APP_NAME } from "@/lib/constants";
import { WorkspaceUtilities } from "./workspace-utilities";
import styles from "./conversation-layout.module.css";
import { useWorkspaceViewStore } from "@/stores/workspace-view-store";
import { Attention, type AttentionItem } from "@/components/workbench/attention";
import { roomPath, useWorkbenchData, type DocumentRun } from "@/components/workbench/shared";
import type { DocumentTarget } from "@/components/workbench/document-dialog";

const DocumentDialog = dynamic(() =>
  import("@/components/workbench/document-dialog").then((mod) => mod.DocumentDialog),
);
const ScheduleView = dynamic(() =>
  import("@/components/workbench/schedule-view").then((mod) => mod.ScheduleView),
);
const ScriptedDemoThread = dynamic(() =>
  import("./scripted-demo-thread").then((mod) => mod.ScriptedDemoThread),
);

export function ChatContainer({
  scriptedDemo = false,
}: {
  scriptedDemo?: boolean;
}) {
  const ui = useWorkspaceText();
  const owner = useAuthStore((state) => state.user?.id);
  const { queues: queueMemory } = useMemo(() => ({ owner, queues: createCliQueueMemory() }), [owner]);
  const {
    currentConversationId,
    currentMessages,
    isLoading,
    conversations,
    createConversation,
    selectConversation,
    adoptConversation,
    openConversationAfterLoad,
    startNewChat,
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
  const [cliToolbar, setCliToolbar] = useState<HTMLDivElement | null>(null);
  const [documentTarget, setDocumentTarget] = useState<DocumentTarget>();
  const scheduleOpen = useChatSidebarStore((state) => state.scheduleOpen);
  const setScheduleOpen = useChatSidebarStore((state) => state.setScheduleOpen);
  const [scheduleRoom, setScheduleRoom] = useState<string>();
  const [scheduleTarget, setScheduleTarget] = useState<AttentionItem>();
  const [scheduleError, setScheduleError] = useState("");
  const history = useChatHistory(scheduleOpen
    ? { screen: "schedule", roomId: scheduleRoom, target: scheduleTarget }
    : { screen: "chat", roomId: currentConversationId });
  const workbenchOpener = useRef<HTMLButtonElement>(null);
  const headerWorkbenchButton = useRef<HTMLButtonElement>(null);
  const workspaceFilesButton = useRef<HTMLButtonElement>(null);
  const [workspaceFilesRoom, setWorkspaceFilesRoom] = useState<string | null>(null);
  const [filesSheetOpen, setFilesSheetOpen] = useState(false);
  const approved = useWorkbenchData<DocumentRun[]>(
    roomPath(currentConversationId ?? "") + "/documents/runs?current_only=true&limit=100",
    false,
    !!currentConversationId,
  );

  function openWorkbench(event: MouseEvent<HTMLButtonElement>) {
    workbenchOpener.current = event.currentTarget;
    setDocumentTarget(undefined);
    setWorkbenchOpen(true);
  }

  function openDocument(target: DocumentTarget, stay: (message?: string) => void) {
    const open = async () => {
      if (target.roomId !== currentConversationId && await openConversationAfterLoad(target.roomId) !== "opened") {
        const artifact = useFilePreviewStore.getState();
        if (artifact.dirty) artifact.guard(() => void open(), stay);
        else stay("이 채팅방을 더 이상 열 수 없습니다.");
        return;
      }
      workbenchOpener.current = scheduleOpen ? null :
        document.activeElement instanceof HTMLButtonElement ? document.activeElement : null;
      setScheduleOpen(false);
      setDocumentTarget(target);
      setWorkbenchOpen(true);
    };
    if (target.roomId === currentConversationId) void open();
    else useCliRunGuardStore.getState().guard(() => void open(), stay);
  }

  function enterSchedule(roomId?: string, target?: AttentionItem) {
    useFilePreviewStore.getState().reset();
    useSourcesPanelStore.getState().close();
    setWorkspaceFilesRoom(null);
    setScheduleTarget(target);
    setScheduleRoom(roomId);
    setScheduleError("");
    setScheduleOpen(true);
  }

  function showSchedules(target?: AttentionItem, stay?: () => void) {
    useFilePreviewStore.getState().guard(() => {
      enterSchedule(target?.room_id ?? currentConversationId ?? conversations[0]?.id, target);
    }, stay);
  }

  function goBack() {
    if (!history.previous) return;
    const changesRoom = history.previous.screen === "chat" && history.previous.roomId !== currentConversationId;
    const guard = changesRoom ? useCliRunGuardStore.getState().guard : useFilePreviewStore.getState().guard;
    guard(() => void history.restorePrevious(async (destination, stillCurrent) => {
      if (destination.screen === "schedule") {
        enterSchedule(destination.roomId, destination.target);
      } else {
        if (changesRoom && destination.roomId) {
          const result = await openConversationAfterLoad(destination.roomId, () =>
            stillCurrent() && useChatSidebarStore.getState().scheduleOpen === scheduleOpen,
          );
          if (result === "failed") toast.error(ui("채팅방을 열지 못했습니다. 다시 시도해 주세요."));
          if (result === "missing") toast.error(ui("이 채팅방을 더 이상 열 수 없습니다."));
          if (result !== "opened") return result;
        }
        if (changesRoom && !destination.roomId) void startNewChat();
        setScheduleOpen(false);
        requestAnimationFrame(() => chatHeading.current?.focus({ preventScroll: true }));
      }
      return "opened";
    }));
  }

  function openAttention(item: AttentionItem, stay: (message?: string) => void) {
    if (item.kind === "document") openDocument({ roomId: item.room_id, runId: item.run_id }, stay);
    else showSchedules(item, stay);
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
  const scheduleControls = (
    <>
      {missed.isError && (
        <Button size="sm" variant="ghost" onClick={() => void missed.refetch()}>{ui("예약 조회 다시 하기")}</Button>
      )}
      {!!missed.data?.length && (
        <Button size="sm" variant="ghost" onClick={() => setDismissedRules([])}>{ui("놓친 예약")}</Button>
      )}
    </>
  );

  const selectedFile = useFilePreviewStore((state) => state.workspace?.roomId === currentConversationId
    ? state.workspace?.filename : undefined);
  const detailOpen = useFilePreviewStore((state) => !!state.file) || !!selectedFile;
  const sourcesOpen = useSourcesPanelStore((state) => state.isOpen);
  const workspaceFilesOpen = Boolean(currentConversationId && workspaceFilesRoom === currentConversationId);
  useLayoutEffect(() => {
    useFilePreviewStore.getState().reset();
    useSourcesPanelStore.getState().close();
    setWorkspaceFilesRoom(null);
    setFilesSheetOpen(false);
  }, [key]);
  useEffect(() => () => useChatSidebarStore.getState().setScheduleOpen(false), []);

  const createRoom = useCallback(
    async (prompt: string, signal?: AbortSignal | null) => {
      signal?.throwIfAborted();
      const { currentConversationId, navigationVersion } = useConversationStore.getState();
      if (currentConversationId) {
        throw new Error("채팅방이 바뀌었습니다. 현재 방에서 다시 보내 주세요.");
      }
      const room = await createConversation(prompt.slice(0, 60));
      if (!room) throw new Error("새 채팅방을 만들지 못했습니다.");
      signal?.throwIfAborted();
      const current = useConversationStore.getState();
      if (current.currentConversationId || current.navigationVersion !== navigationVersion) {
        throw new Error("채팅방이 바뀌었습니다. 현재 방에서 다시 보내 주세요.");
      }
      draft.current = { generation: draft.current.generation + 1, adoptedRoom: room.id };
      void adoptConversation(room.id);
      return room.id;
    },
    [createConversation, adoptConversation],
  );

  const saved = useSavedRoomMessages(currentConversationId, currentMessages);
  const demoMessages = useChatStore((state) => (scriptedDemo ? state.messages : null));
  const workbenchMessages =
    demoMessages?.filter((message) => message.conversationId === currentConversationId) ?? saved;
  const latestApproved = approved.data?.find((run) => run.is_current && run.status === "APPROVED");
  const documentEntry = !currentConversationId ? (
    <ChatEmptyState onOpenWorkbench={openWorkbench} />
  ) : latestApproved && (
    <div className="border-workspace-divider flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 border-b py-2">
      <FileSpreadsheet className="text-muted-foreground size-4 shrink-0" aria-hidden="true" />
      <p className="text-body min-w-0 flex-1 wrap-anywhere">
        {ui("{0} · 확정본 {1}", [latestApproved.workbook_filename, latestApproved.id.slice(0, 8)])}
      </p>
      <Button type="button" variant="ghost" size="sm" aria-haspopup="dialog"
        onClick={(event) => {
          workbenchOpener.current = event.currentTarget;
          setDocumentTarget({ roomId: currentConversationId, runId: latestApproved.id });
          setWorkbenchOpen(true);
        }}>{ui("채팅의 확정본 보기")}
      </Button>
    </div>
  );
  const title = conversations.find((c) => c.id === currentConversationId)?.title;
  const row = useRef<HTMLDivElement>(null);
  const workspace = useRef<HTMLDivElement>(null);
  const showRooms = !startupReview && !checkingSchedules;
  const panels = useWorkspacePanels(workspace, {
    rooms: showRooms, preview: detailOpen && !scheduleOpen, files: workspaceFilesOpen && !scheduleOpen,
  });
  const roomListAction = panels.rooms ? undefined : panels.compact ? "open" : "expand";
  const filesParked = !panels.files && (sourcesOpen || (detailOpen && !filesSheetOpen));
  const previewParked = !panels.preview && (sourcesOpen || (workspaceFilesOpen && !panels.files && filesSheetOpen));
  useEffect(() => { if (panels.files) setFilesSheetOpen(false); }, [panels.files]);

  function toggleWorkspaceFiles() {
    const open = workspaceFilesOpen && !filesParked;
    useSourcesPanelStore.getState().close();
    setWorkspaceFilesRoom(open ? null : currentConversationId);
    setFilesSheetOpen(!open && !panels.files);
  }

  function edge(pane: WorkspacePane, label: string, controls: string) {
    return <PaneDivider key={pane} label={ui(label)} controls={controls} {...panels.divider(pane)} />;
  }
  const restoreViewFocus = useCallback(() => {
    row.current?.querySelector<HTMLElement>(
      scheduleOpen ? "[data-schedule-heading]" : "[data-chat-room-heading]",
    )?.focus({ preventScroll: true });
  }, [scheduleOpen]);
  return (
    <div ref={workspace} className="flex min-h-0 min-w-0 flex-1">
      {showRooms && (
        <ConversationSidebar docked={panels.rooms} width={panels.rooms ? panels.widths.roomWidth : undefined}
          scheduleActive={scheduleOpen} onSchedule={() => showSchedules()}
          onShowConversations={() => setScheduleOpen(false)} />
      )}
      {panels.rooms && edge("roomWidth", "대화 목록 너비 조절", "workspace-conversations")}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-clip">
        {(startupReview || checkingSchedules) && (
          <header data-workspace-toolbar="chat" data-native-primary-toolbar
            className={`${styles.toolbar} flex shrink-0 items-center justify-between gap-2 px-3`}>
            <span className="text-base font-semibold">{APP_NAME}</span>
            <WorkspaceUtilities placement="toolbar" />
          </header>
        )}
        <A2uiHostProvider value={{ conversationId: currentConversationId, officeInPanel: true }}>
            <div ref={row} className="flex min-h-0 min-w-0 flex-1">
              <MissedSchedules
                missed={missed}
                startup={startupReview}
                open={showReviewDialog}
                onDismiss={dismissMissedSchedules}
                onOpenRoom={(roomId) =>
                  useCliRunGuardStore.getState().guard(() => { setScheduleOpen(false); void selectConversation(roomId); })
                }
                onRestoreFocus={restoreViewFocus}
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
                  {scheduleOpen && (
                    <ScheduleView
                      roomListAction={roomListAction}
                      rooms={conversations}
                      roomId={scheduleRoom ?? currentConversationId ?? conversations[0]?.id ?? ""}
                      target={scheduleTarget}
                      onRoomChange={(roomId) => {
                        setScheduleTarget(undefined);
                        setScheduleError("");
                        setScheduleRoom(roomId);
                      }}
                      onOpenDocument={(target) => openDocument(target, (message) => {
                        if (message) setScheduleError(message);
                      })}
                      controls={scheduleControls}
                      error={scheduleError}
                      onBack={history.previous ? goBack : undefined}
                    />
                  )}
                  <section
                    aria-label={ui("에이전트 대화")}
                    data-reading-width={readingWidth}
                    className={`${styles.readingRegion} ${scheduleOpen ? "hidden" : "flex"} min-h-0 min-w-0 flex-1 flex-col`}
                  >
                    <header data-workspace-toolbar="chat" data-native-primary-toolbar={!!roomListAction || undefined}
                      className={`${styles.toolbar} flex shrink-0 items-center justify-between gap-2 px-3`}>
                      <div className="flex min-w-0 items-center gap-2">
                        {roomListAction && <RoomListToggle action={roomListAction} />}
                        <WorkspaceBackButton onBack={history.previous ? goBack : undefined} />
                        <h1
                          data-chat-room-heading
                          ref={chatHeading}
                          tabIndex={-1}
                          className="text-foreground min-w-0 truncate text-sm font-semibold"
                          title={title}
                        >
                          {title || (currentConversationId ? ui("대화") : ui("새 대화"))}
                        </h1>
                      </div>
                      <div className={`${styles.toolbarActions} text-muted-foreground flex shrink-0 items-center justify-end gap-0.5`}>
                        <Attention labelClassName={styles.toolbarLabel} onChoose={openAttention} />
                        {currentConversationId && (
                          <ControlTooltip label={ui("문서 작업 열기")}>
                            <Button
                              ref={headerWorkbenchButton}
                              type="button"
                              variant="ghost"
                              size="compact"
                              aria-label={ui("문서 작업 열기")}
                              aria-haspopup="dialog"
                              onClick={openWorkbench}
                            >
                              <FileSpreadsheet aria-hidden="true" />
                              <span className={styles.toolbarLabel}>{ui("문서 작업")}</span>
                            </Button>
                          </ControlTooltip>
                        )}
                        {!scriptedDemo && <div ref={setCliToolbar} className={`${styles.toolbarPortal} contents`} />}
                        <AppearanceSettingsButton compact />
                        {currentConversationId && (
                          <ControlTooltip label={ui("작업 파일")}>
                            <Button type="button" size="icon-sm" variant="ghost"
                              ref={workspaceFilesButton} aria-label={ui("작업 파일")}
                              aria-expanded={workspaceFilesOpen && !filesParked} onClick={toggleWorkspaceFiles}>
                              <PanelRight aria-hidden="true" />
                            </Button>
                          </ControlTooltip>
                        )}
                      </div>
                    </header>
                    {scriptedDemo ? (
                      <ScriptedDemoThread>{documentEntry}</ScriptedDemoThread>
                    ) : (
                      <CliThread
                        key={`${owner ?? ""}:${key}`}
                        initialRoom={currentConversationId}
                        createRoom={createRoom}
                        queueMemory={queueMemory}
                        roomTitle={title || (currentConversationId ? ui("대화") : ui("새 대화"))}
                        toolbar={cliToolbar}
                        detailOpen={detailOpen || sourcesOpen || workspaceFilesOpen}
                        savedMessages={saved}
                      >
                        {documentEntry}
                      </CliThread>
                    )}
                  </section>
                  <DocumentDialog
                    target={documentTarget}
                    busy={isLoading}
                    files={workbenchMessages.flatMap((message) => message.files ?? [])}
                    open={workbenchOpen}
                    onOpenChange={(open) => {
                      setWorkbenchOpen(open);
                      if (!open && currentConversationId) void approved.refetch();
                    }}
                    onOpenNotice={item=>{setWorkbenchOpen(false);showSchedules(item);}}
                    onCloseAutoFocus={restoreWorkbenchFocus}
                  />
                  {panels.preview && edge("previewWidth", "미리보기 너비 조절", "workspace-file-preview")}
                  <FilePreviewPanel roomId={currentConversationId} docked={panels.preview}
                    width={panels.widths.previewWidth} parked={previewParked}
                    onShowFiles={!panels.preview && currentConversationId ? () => {
                      setWorkspaceFilesRoom(currentConversationId);
                      setFilesSheetOpen(true);
                    } : undefined} />
                  {panels.files && edge("filesWidth", "작업 파일 너비 조절", "workspace-files")}
                  {workspaceFilesOpen && currentConversationId && <WorkspaceFiles room={currentConversationId}
                    docked={panels.files} width={panels.widths.filesWidth} parked={filesParked}
                    selected={selectedFile} invoker={workspaceFilesButton.current}
                    onClose={() => {
                      setWorkspaceFilesRoom(null);
                      setFilesSheetOpen(false);
                    }}
                    onSelect={(filename, invoker) => {
                      if (filename === selectedFile) {
                        setFilesSheetOpen(false);
                        if (!panels.files && panels.preview) requestAnimationFrame(() => {
                          document.querySelector<HTMLElement>("#workspace-file-preview h2")
                            ?.focus({ preventScroll: true });
                        });
                        return;
                      }
                      const artifact = useFilePreviewStore.getState();
                      artifact.guard(() => {
                        artifact.openWorkspace({ roomId: currentConversationId, filename }, invoker);
                        setFilesSheetOpen(false);
                      });
                    }} />}
                  <SourcesPanel />
                </>
              )}
            </div>
        </A2uiHostProvider>
      </div>
    </div>
  );
}
