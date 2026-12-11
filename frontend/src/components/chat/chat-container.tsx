"use client";

import { WorkspaceNotice } from "@/components/workbench/workspace-notice";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { Fragment, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { MouseEvent } from "react";
import dynamic from "next/dynamic";
import { useQuery } from "@tanstack/react-query";
import { FileSpreadsheet, PanelRight, SquarePen } from "lucide-react";
import { toast } from "sonner";
import { fetchRoomArtifacts } from "@/api/artifacts";
import { fetchChatWorkspace } from "@/api/workspaces";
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
import { useArtifactPanelStore } from "@/stores/artifact-panel-store";
import { useSourcesPanelStore } from "@/stores/sources-panel-store";
import { A2uiHostProvider } from "@/components/a2ui";
import { ArtifactPanel } from "@/components/workbench/artifact-panel";
import { CliThread } from "@/components/workbench/cli-thread";
import { createCliQueueMemory } from "@/components/workbench/cli-message-queue";
import { MissedSchedules, useMissedSchedules } from "@/components/workbench/missed-schedules";
import { FilePreviewPanel, WorkspaceDiscardDialog } from "./file-preview-panel";
import { ChatDetailPanel } from "./chat-detail-panel";
import { WorkspaceFiles } from "./workspace-files";
import { SourcesPanel } from "./sources-panel";
import { SetupGuidePanel } from "@/components/workbench/desktop-setup-guide";
import { ChatEmptyState } from "./chat-empty-state";
import { ConversationSidebar } from "./conversation-sidebar";
import { PaneDivider } from "./pane-divider";
import { useWorkspacePanels, type WorkspacePane } from "./workspace-panels";
import { RoomListToggle } from "./room-list-toggle";
import { WorkspaceFrontSwitch } from "./workspace-front-switch";
import { RoomWorkWidgets, WORKING_RUN } from "./room-work-widgets";
import { useWorkspaceLayout, WorkspaceChatSlotScope } from "@/components/layout/workspace-grid";
import { WorkspaceBackButton } from "./workspace-back-button";
import { useChatHistory } from "./use-chat-history";
import { AppearanceSettingsButton } from "@/components/settings/appearance-settings-button";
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

/** Waiting checks open in the order the room list ranks them. */
const ATTENTION_ORDER: AttentionItem["kind"][] = ["login", "captcha", "consent", "notice", "document"];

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
    attentionCount,
    recentApproved,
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
  const [dismissedRules, setDismissedRules] = useState<string[]>([]);
  const showMissedPanel = missed.data?.some(({ rule_id }) => !dismissedRules.includes(rule_id)) ?? false;
  const chatHeading = useRef<HTMLHeadingElement>(null);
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
  const approved = useWorkbenchData<DocumentRun[]>(
    roomPath(currentConversationId ?? "") + "/documents/runs?current_only=true&limit=100",
    false,
    !!currentConversationId,
  );

  const attention = useWorkbenchData<AttentionItem[]>("attention", 10_000, !!currentConversationId);
  const roomAttention = (attention.data ?? []).filter((item) => item.room_id === currentConversationId);
  const latestRuns = useWorkbenchData<DocumentRun[]>(
    roomPath(currentConversationId ?? "") + "/documents/runs?limit=1",
    // The document panel changes runs without telling the chat, so follow it closely while it is open.
    (runs) => (workbenchOpen || (runs?.[0] && WORKING_RUN.has(runs[0].status)) ? 3_000 : 10_000),
    !!currentConversationId,
  );
  const latestRun = latestRuns.data?.[0];
  const runSignal = latestRun ? `${latestRun.id}:${latestRun.status}` : "";
  const [runSeen, setRunSeen] = useState({ signal: "", at: 0 });
  if (runSeen.signal !== runSignal) setRunSeen({ signal: runSignal, at: Date.now() });
  const refetchAttention = attention.refetch;
  useEffect(() => {
    if (runSignal) void refetchAttention();
  }, [runSignal, refetchAttention]);
  const attentionFresh = attention.isSuccess && attention.dataUpdatedAt >= runSeen.at;

  /** Same check as the attention panel: the item may have been handled since the last poll. */
  async function openCheckedAttention(item: AttentionItem, stay: (message?: string) => void) {
    const latest = await refetchAttention();
    if (latest.isError) return stay("확인 필요 항목을 다시 읽지 못했습니다.");
    if (!latest.data?.some((row) => row.run_id === item.run_id && row.kind === item.kind))
      return stay("이미 처리됐거나 더 이상 볼 수 없는 항목입니다.");
    openAttention(item, stay);
  }

  function openRunFromChat(runId: string, invoker: HTMLButtonElement) {
    if (!currentConversationId) return;
    const roomId = currentConversationId;
    useFilePreviewStore.getState().guard(() => {
      workbenchOpener.current = invoker;
      setDocumentTarget({ roomId, runId });
      setWorkbenchOpen(true);
    }, undefined, "workbench");
  }

  function openWorkbench(event: MouseEvent<HTMLButtonElement>) {
    const opener = event.currentTarget;
    if (workbenchOpen && useFilePreviewStore.getState().workbenchDirty) {
      document.querySelector<HTMLElement>("#workspace-document h2")?.focus({ preventScroll: true });
      return;
    }
    workbenchOpener.current = opener;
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
    if (target.roomId === currentConversationId) useFilePreviewStore.getState().guard(() => void open(), stay, "workbench");
    else useCliRunGuardStore.getState().guard(() => void open(), stay);
  }

  function enterSchedule(roomId?: string, target?: AttentionItem) {
    useChatSidebarStore.getState().close();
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
    }, stay, "preview");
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

  useEffect(() => {
    if (!missed.data) return;
    const rows = missed.data;
    setDismissedRules((current) => {
      const remaining = current.filter((id) => rows.some(({ rule_id }) => rule_id === id));
      return remaining.length === current.length ? current : remaining;
    });
  }, [missed.data]);

  function dismissMissedSchedules() {
    setDismissedRules(missed.data?.map(({ rule_id }) => rule_id) ?? []);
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

  const selectedWorkspace = useFilePreviewStore((state) =>
    state.workspace?.roomId === currentConversationId ? state.workspace : undefined,
  );
  const selectedFile = selectedWorkspace?.filename;
  const selectedFileSection = selectedWorkspace?.section;
  const selectedFileDir = selectedWorkspace?.dir ?? "";
  const artifactRoomId = useArtifactPanelStore((state) => state.roomId);
  const artifactId = useArtifactPanelStore((state) => state.artifactId);
  const artifactAutoOpened = useArtifactPanelStore((state) => state.autoOpened);
  const artifactInvoker = useArtifactPanelStore((state) => state.invoker);
  const artifactCloseRequestedAt = useArtifactPanelStore((state) => state.closeRequestedAt);
  const artifactPermissionLevel = useArtifactPanelStore((state) => state.permissionLevel);
  const artifactOpen = Boolean(currentConversationId && artifactRoomId === currentConversationId && artifactId);
  const chatWorkspaceQuery = useQuery({
    queryKey: ["workbench", owner, "chat-workspace", currentConversationId],
    enabled: Boolean(currentConversationId),
    queryFn: ({ signal }) => fetchChatWorkspace(currentConversationId!, signal),
    staleTime: 30_000,
    retry: false,
  });
  const roomArtifactsQuery = useQuery({
    queryKey: ["workbench", owner, "room-artifacts", currentConversationId],
    enabled: artifactOpen,
    queryFn: ({ signal }) => fetchRoomArtifacts(currentConversationId!, signal),
    staleTime: 10_000,
    retry: false,
  });
  const activeArtifact = artifactOpen
    ? (roomArtifactsQuery.data?.items.find((item) => item.id === artifactId) ?? null)
    : null;
  const detailOpen = useFilePreviewStore((state) => !!state.file) || !!selectedFile;
  const workspaceFilesOpen = Boolean(currentConversationId && workspaceFilesRoom === currentConversationId);
  useLayoutEffect(() => {
    useFilePreviewStore.getState().reset();
    useArtifactPanelStore.getState().closeArtifact();
    useSourcesPanelStore.getState().close();
    setWorkspaceFilesRoom(null);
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
  const emptyState = !currentConversationId && (
    <ChatEmptyState onOpenWorkbench={openWorkbench} onOpenSchedules={() => showSchedules()}
      approvedName={recentApproved?.filename} onOpenApproved={recentApproved ? () => {
        openDocument({ roomId: recentApproved.room_id, runId: recentApproved.run_id }, (message) => {
          if (message) toast.error(ui(message));
        });
      } : undefined} />
  );
  const documentEntry = emptyState || (currentConversationId && latestApproved && (
    <div className="border-workspace-divider flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 border-b py-2">
      <FileSpreadsheet className="text-muted-foreground size-4 shrink-0" aria-hidden="true" />
      <p className="text-body min-w-0 flex-1 wrap-anywhere">
        {ui("{0} · 확정본 {1}", [latestApproved.workbook_filename, latestApproved.id.slice(0, 8)])}
      </p>
      <Button type="button" variant="ghost" size="sm" aria-expanded={workbenchOpen}
        onClick={(event) => {
          const opener = event.currentTarget;
          useFilePreviewStore.getState().guard(() => {
            workbenchOpener.current = opener;
            setDocumentTarget({ roomId: currentConversationId, runId: latestApproved.id });
            setWorkbenchOpen(true);
          }, undefined, "workbench");
        }}>{ui("채팅의 확정본 보기")}
      </Button>
    </div>
  ));
  const title = conversations.find((c) => c.id === currentConversationId)?.title;
  const workspace = useRef<HTMLDivElement>(null);
  const workspaceLayout = useWorkspaceLayout();
  const compactRoomsOpen = useChatSidebarStore((state) => state.isOpen);
  const panels = useWorkspacePanels(workspace, {
    rooms: true, preview: detailOpen && !scheduleOpen, files: workspaceFilesOpen && !scheduleOpen,
  });
  const roomListVisible = panels.rooms || (panels.compact && compactRoomsOpen);
  const roomListAction = roomListVisible ? undefined : panels.compact ? "open" : "expand";

  function toggleWorkspaceFiles() {
    setWorkspaceFilesRoom(workspaceFilesOpen ? null : currentConversationId);
  }

  function edge(pane: WorkspacePane, label: string, controls: string) {
    return <PaneDivider key={pane} label={ui(label)} controls={controls} {...panels.divider(pane)} />;
  }
  return (
    <div ref={workspace} className={`${styles.layout} flex min-h-0 min-w-0 flex-1`}>
      <ConversationSidebar docked={panels.rooms} compactMode={panels.compact}
        width={panels.rooms ? panels.widths.roomWidth : undefined}
        attention={<Attention count={attentionCount} onChoose={openAttention} />}
        scheduleActive={scheduleOpen} onSchedule={() => showSchedules()}
        onShowConversations={() => setScheduleOpen(false)} />
      {panels.rooms && edge("roomWidth", "대화 목록 너비 조절", "workspace-conversations")}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-clip">
        <A2uiHostProvider value={{ conversationId: currentConversationId, officeInPanel: true }}>
          <div className="flex min-h-0 min-w-0 flex-1">
            <MissedSchedules
              missed={missed}
              open={showMissedPanel}
              onDismiss={dismissMissedSchedules}
              onOpenRoom={(roomId) =>
                useCliRunGuardStore.getState().guard(() => {
                  setScheduleOpen(false);
                  void selectConversation(roomId);
                })
              }
            />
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
            <WorkspaceChatSlotScope value={!scheduleOpen}>
            <section
              aria-label={ui("에이전트 대화")}
              data-reading-width={readingWidth}
              data-workspace-arrangement={workspaceLayout.arrangement}
              data-workspace-front={workspaceLayout.front}
              className={`${styles.readingRegion} ${scheduleOpen ? "hidden" : "flex"} min-h-0 min-w-0 flex-1 flex-col`}
            >
              <header data-workspace-toolbar="chat" data-native-primary-toolbar={!!roomListAction || undefined}
                className={`${styles.toolbar} flex shrink-0 items-center justify-between gap-2 px-3`}>
                <div className="flex min-w-0 items-center gap-2">
                  {roomListAction && <RoomListToggle action={roomListAction} />}
                  {roomListAction && <Button type="button" variant="ghost" size="icon-sm" data-workspace-new-chat
                    aria-label={ui("새 대화")} title={ui("새 대화")} onClick={() => {
                      useCliRunGuardStore.getState().guard(() => {
                        useChatSidebarStore.getState().setView("active");
                        setScheduleOpen(false);
                        void startNewChat();
                      });
                    }}><SquarePen aria-hidden="true" /></Button>}
                  <WorkspaceBackButton onBack={history.previous ? goBack : undefined} />
                  <h1
                    data-chat-room-heading
                    ref={chatHeading}
                    tabIndex={-1}
                    className="text-foreground min-w-0 truncate text-heading"
                    title={title}
                  >
                    {title || (currentConversationId ? ui("대화") : ui("새 대화"))}
                  </h1>
                </div>
                <div className={`${styles.toolbarActions} text-muted-foreground flex shrink-0 items-center justify-end gap-0.5`}>
                  {roomAttention.length > 0 && (
                    <Button type="button" size="compact" variant="secondary" data-room-attention
                      onClick={(event) => {
                        const first = [...roomAttention].sort((a, b) =>
                          ATTENTION_ORDER.indexOf(a.kind) - ATTENTION_ORDER.indexOf(b.kind))[0]!;
                        workbenchOpener.current = event.currentTarget;
                        void openCheckedAttention(first, (message) => { if (message) toast.error(ui(message)); });
                      }}>
                      {ui("확인 필요 {0}건", [roomAttention.length])}
                    </Button>
                  )}
                  <WorkspaceFrontSwitch />
                  {currentConversationId && (
                    <ControlTooltip label={ui("문서 작업 열기")}>
                      <Button
                        ref={headerWorkbenchButton}
                        type="button"
                        variant="ghost"
                        size="compact"
                        aria-label={ui("문서 작업 열기")}
                        aria-expanded={workbenchOpen}
                        onClick={openWorkbench}
                      >
                        <FileSpreadsheet aria-hidden="true" />
                        <span className={styles.toolbarLabel}>{ui("문서 작업")}</span>
                      </Button>
                    </ControlTooltip>
                  )}
                  {!scriptedDemo && <div ref={setCliToolbar} className={`${styles.toolbarPortal} contents`} />}
                  <AppearanceSettingsButton compact workspacePath={chatWorkspaceQuery.data?.path ?? null} />
                  {currentConversationId && (
                    <ControlTooltip label={ui("작업 파일")}>
                      <Button type="button" size="icon-sm" variant="ghost"
                        ref={workspaceFilesButton} aria-label={ui("작업 파일")}
                        aria-expanded={workspaceFilesOpen} onClick={toggleWorkspaceFiles}>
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
                  savedMessages={saved}
                  widgets={currentConversationId && (
                    <RoomWorkWidgets latest={latestRun} approved={latestApproved}
                      attention={roomAttention} attentionFresh={attentionFresh} onDocument={openRunFromChat}
                      onAttention={(item, invoker, stay) => {
                        workbenchOpener.current = invoker;
                        void openCheckedAttention(item, stay);
                      }} />
                  )}
                >
                  {emptyState}
                </CliThread>
              )}
            </section>
            </WorkspaceChatSlotScope>
            <DocumentDialog
              target={documentTarget}
              createRoom={createRoom}
              busy={isLoading}
              files={workbenchMessages.flatMap((message) => message.files ?? [])}
              open={workbenchOpen}
              onOpenChange={(open) => {
                setWorkbenchOpen(open);
                if (!open && currentConversationId) {
                  void approved.refetch();
                  void latestRuns.refetch();
                  void attention.refetch();
                }
              }}
              onOpenNotice={item=>{setWorkbenchOpen(false);showSchedules(item);}}
              invoker={workbenchOpener.current ?? headerWorkbenchButton.current}
              // A room created from the empty chat replaces its card with the toolbar button.
              returnFocus={() => headerWorkbenchButton.current}
            />
            {panels.dockOrder.map((pane) => pane === "previewWidth" ? (
              <Fragment key={pane}>
                {panels.preview && edge("previewWidth", "미리보기 너비 조절", "workspace-file-preview")}
                <FilePreviewPanel roomId={currentConversationId} docked={panels.preview}
                  width={panels.widths.previewWidth}
                  onShowFiles={!panels.preview && currentConversationId ? () => {
                    setWorkspaceFilesRoom(currentConversationId);
                  } : undefined} />
              </Fragment>
            ) : (
              <Fragment key={pane}>
                {panels.files && edge("filesWidth", "작업 파일 너비 조절", "workspace-files")}
                {workspaceFilesOpen && currentConversationId && <WorkspaceFiles room={currentConversationId}
                  docked={panels.files} width={panels.widths.filesWidth}
                  selected={selectedFile} selectedSection={selectedFileSection} selectedDir={selectedFileDir}
                  invoker={workspaceFilesButton.current}
                  onClose={() => setWorkspaceFilesRoom(null)}
                  onSelect={(filename, invoker, section, dir = "") => {
                    if (filename === selectedFile && section === selectedFileSection && dir === selectedFileDir) {
                      document.querySelector<HTMLElement>("#workspace-file-preview h2")
                        ?.focus({ preventScroll: true });
                      return;
                    }
                    useFilePreviewStore
                      .getState()
                      .openWorkspace(
                        { roomId: currentConversationId, filename, section, ...(dir ? { dir } : {}) },
                        invoker,
                      );
                  }} />}
              </Fragment>
            ))}
            <SourcesPanel />
            <WorkspaceNotice />
            {activeArtifact && currentConversationId && !scheduleOpen && (
              <ChatDetailPanel
                pane="preview"
                panelId="workspace-artifact"
                title={activeArtifact.title}
                subtitle={`v${activeArtifact.current_version}`}
                closeLabel={ui("패널 접기")}
                focusOnOpen={!artifactAutoOpened}
                invoker={artifactInvoker}
                onClose={() => useArtifactPanelStore.getState().requestClose()}
              >
                <ArtifactPanel
                  key={activeArtifact.id}
                  room={currentConversationId}
                  artifact={activeArtifact}
                  permissionLevel={artifactPermissionLevel}
                  externalCloseRequest={artifactCloseRequestedAt}
                  embedded
                  onClose={() => useArtifactPanelStore.getState().completeCloseOrSwitch()}
                  onCancelClose={() => useArtifactPanelStore.getState().cancelPendingCloseOrSwitch()}
                  onDirtyChange={(dirty) => useArtifactPanelStore.getState().setDirty(dirty)}
                  onRequestRevert={(promptText) =>
                    useArtifactPanelStore.getState().requestRevert(promptText)
                  }
                  onOpenWorkbook={() => setWorkbenchOpen(true)}
                />
              </ChatDetailPanel>
            )}
            <SetupGuidePanel />
            <WorkspaceDiscardDialog />
          </div>
        </A2uiHostProvider>
      </div>
    </div>
  );
}
