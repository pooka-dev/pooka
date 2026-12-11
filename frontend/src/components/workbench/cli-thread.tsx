"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { HttpAgent, type Message } from "@ag-ui/client";
import { skipToken, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUp, LoaderCircle, ShieldCheck, Square } from "lucide-react";
import {
  AssistantRuntimeProvider,
  ComposerPrimitive,
  ExportedMessageRepository,
  ThreadPrimitive,
  useAui,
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
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { isApiRunner } from "@/api/api-keys";
import { parseTokenUsage, type TokenUsage } from "@/api/token-usage";
import { useRefreshTokenUsage } from "@/domain/runtime/use-token-usage";
import type { CliAccountEngine } from "@/api/cli-accounts";
import { CliConnect, isCliAccount } from "./cli-connect";
import { useDesktopShell } from "./desktop-setup-guide";
import { useSetupGuideStore } from "@/stores/setup-guide-store";
import { WorkspaceChatSlot } from "@/components/layout/workspace-grid";
import { RunActivity, type RunStep } from "./run-activity";
import { ReplyUsageContext } from "./token-usage";
import {
  AttachmentChips, AttachmentPicker, draftUrls, PageSuggestions, ScreenDropOverlay, useComposerAttachments,
  useScreenFileInput, type WebSourceResult,
} from "./cli-attachments";
import { apiClient } from "@/lib/api-client";

import {
  cliEventStream,
  type CliPageReadData,
  type CliPageRequestData,
  type CliQuestionData,
  type CliStatus,
  type CliToolActivityData,
  type CliToolRequestData,
} from "@/lib/cli-agui";
import {
  DEFAULT_CLI_MODEL_PREFERENCE,
  readCliChat,
  saveCliChatPreference,
  type CliChatPreference,
  type Effort,
  type PermissionLevel,
} from "@/lib/cli-chat-preferences";
import { fetchRoomArtifacts } from "@/api/artifacts";
import { fetchExtensionsCatalog } from "@/api/extensions-catalog";
import { fetchSkills, type SkillItem } from "@/api/skills";
import { switchChatWorkspace } from "@/api/workspaces";
import { A2uiSurfaces } from "@/components/a2ui";
import { useExtensionSettings } from "@/domain/runtime/use-extension-settings";
import { useArtifactPanelStore } from "@/stores/artifact-panel-store";
import { useSettingsViewStore } from "@/stores/settings-view-store";
import { ArtifactCard } from "./artifact-card";
import { PermissionChip } from "./permission-chip";
import { CliToolActivityList, CliToolRequest } from "./cli-tool-request";
import {
  extractSlashQuery,
  SkillChipBar,
  SlashSkillPalette,
  stripTrailingSlashToken,
  type SelectedSkillChip,
} from "./slash-skill-palette";
import { WorkspaceChip } from "./workspace-chip";
import { useDiscoveryDismissal } from "./use-discovery-dismissal";
import { DiscoveryBanner } from "./discovery-banner";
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
import { useCliMessageQueue, type CliQueueMemory, type QueuedCliMessage } from "./cli-message-queue";
import { CliQueuePanel } from "./cli-queue-panel";
import { CliOutboundReview, type CliInputComparison } from "./cli-outbound-review";
import { CliPageReads, CliPageRequest } from "./cli-page-request";
import { CliQuestion } from "./cli-question";
import { FilePseudonymPanel } from "./file-pseudonym-panel";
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
  type RuntimeInfo,
} from "./shared";
import { runtimeDoctorChecking, runtimeDoctorError, useRuntimeDoctor } from "@/domain/runtime/use-runtime-doctor";

/** The typed message followed by its attachment blocks, or the blocks alone. */
// A request to use a browser, in Korean or English, without a page address to read.
const BROWSER_REQUEST = /ego[\s-]?(?:browser|lite)|브라우저(?:로|에서|를|에)|\bbrowser\b/iu;

function withAttachments(text: string, attachments: string) {
  if (!attachments) return text;
  return text.trim() ? `${text.trim()}\n\n${attachments}` : attachments;
}

type CliMessage = { role: "user" | "assistant"; content: string; started_at?: string; usage?: unknown };
type CliTranscript = { messages: CliMessage[]; preferences?: CliChatPreference | null };
type Submission = InputDestination & {
  text: string;
  savePreference: boolean;
  preferenceModel?: string;
  permissionLevel: PermissionLevel;
  explicitPermissionLevel?: PermissionLevel;
  skillIds?: string[];
  fromQueue?: boolean;
  selection?: { id: string; fragment: number };
  liveInput: boolean;
  pageTool?: boolean;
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
  queueMemory?: CliQueueMemory;
  /** Shown in the session view as "<room> · 읽기 전용". */
  roomTitle?: string;
  toolbar?: HTMLElement | null;
  children?: ReactNode;
  /** Status cards for this room's work, after the latest message. */
  widgets?: ReactNode;
  savedMessages?: ChatMessage[];
}

/** The runner name a response shows, independent of the doctor's longer labels. */
const RUNNER_LABEL: Record<string, string> = {
  claude: "Claude Code", codex: "Codex", agy: "Antigravity",
  anthropic: "Anthropic API", openai: "OpenAI API", google: "Google API",
};
const runnerLabel = (engine: string) => RUNNER_LABEL[engine] ?? engine;

/** Chat-side state of the latest attempt. `accepted` waits for the server's run id. */
type ChatPhase = "accepted" | CliPhase;
interface CurrentRun {
  room: string;
  run: string | null;
  engine: string;
  destination: InputDestination;
  phase: ChatPhase;
  /** Local stop was requested but its result could not be read back. */
  unconfirmed?: boolean;
  recovery?: { text: string; submitted: string; remainder?: string; deliveryUnknown: boolean; detail?: string };
  followup?: boolean;
  question?: CliQuestionData;
  pageRequest?: CliPageRequestData;
  pages?: CliPageReadData[];
  toolRequest?: CliToolRequestData;
  toolActivities?: CliToolActivityData[];
  fallbackLevel?: PermissionLevel;
  comparison?: CliInputComparison;
  inputDisplayLimited?: boolean;
  startedAt?: number;
  usage?: TokenUsage;
}
const LIVE: ReadonlySet<ChatPhase> = new Set(["accepted", "connecting", "running", "stopping"]);
/** Leaving or stopping now ends this attempt (saving included: the answer is not stored yet). */
const BUSY: ReadonlySet<ChatPhase> = new Set([...LIVE, "saving"]);

function runStep(run: CurrentRun): RunStep {
  if (run.unconfirmed) return "unconfirmed";
  if (run.recovery?.deliveryUnknown) return "unknown";
  return run.phase;
}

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
  queueMemory,
  roomTitle,
  toolbar,
  children,
  widgets,
  savedMessages = EMPTY_ROOM_MESSAGES,
}: CliThreadProps) {
  const ui = useWorkspaceText();
  const [openedRoom] = useState(initialRoom);
  const [errorFilePanelOpen, setErrorFilePanelOpen] = useState(false);
  const doctor = useRuntimeDoctor();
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
  // API key runners join once a key is connected; until then the setup guide offers them.
  const candidates = orderedRuntimes(doctor.data, "chat").filter(
    (r) => isCliAccount(r.id) || (isApiRunner(r.id) && r.available),
  );
  const historyError = openedRoom && !history.data && history.error;
  if ((openedRoom && history.isPending) || historyError) {
    return (
      <div className={`${layout.readingColumn} min-h-0 overflow-y-auto py-4`}>
        {children}
        {savedMessages.length > 0 && <MessageList messages={savedMessages} />}
        {historyError && openedRoom ? (
          <>
            <Notice error={historyError} />
            <Button variant="outline" onClick={() => history.refetch()}>{ui("대화 기록 다시 읽기")}
            </Button>
            <details
              className="border-workspace-divider mt-3 rounded-md border p-3"
              onToggle={(event) => setErrorFilePanelOpen(event.currentTarget.open)}
            >
              <summary className="text-body cursor-pointer font-medium">{ui("파일 보호")}</summary>
              <div className="pt-2">
                <FilePseudonymPanel resolveRoom={async () => openedRoom} open={errorFilePanelOpen} />
              </div>
            </details>
          </>
        ) : (
          <p role="status">{ui("대화 기록을 불러오는 중…")}</p>
        )}
      </div>
    );
  }
  return (
    <InteractiveThread
      initialRoom={openedRoom}
      currentRoom={initialRoom}
      createRoom={createRoom}
      queueMemory={queueMemory}
      roomTitle={roomTitle}
      toolbar={toolbar}
      savedMessages={savedMessages}
      history={history.data?.messages ?? EMPTY_HISTORY}
      initialPreference={history.data?.preferences ?? null}
      engines={candidates}
      checking={runtimeDoctorChecking(doctor)}
      doctorError={runtimeDoctorError(doctor)}
      refresh={() => doctor.refetch()}
      widgets={widgets}
    >
      {children}
    </InteractiveThread>
  );
}

function InteractiveThread({
  savedMessages = EMPTY_ROOM_MESSAGES,
  initialRoom,
  currentRoom,
  history,
  initialPreference,
  engines,
  createRoom,
  queueMemory,
  roomTitle,
  toolbar,
  children,
  widgets,
  checking,
  doctorError,
  refresh,
}: CliThreadProps & {
  currentRoom: string | null;
  history: CliMessage[];
  initialPreference: CliChatPreference | null;
  engines: RuntimeInfo[];
  checking: boolean;
  doctorError: unknown;
  refresh: () => void;
}) {
  const ui = useWorkspaceText();
  const activeRoom = useRef(initialRoom);
  if (currentRoom && !activeRoom.current) activeRoom.current = currentRoom;
  const create = useRef(createRoom);
  create.current = createRoom;
  const creatingRoom = useRef<Promise<string> | null>(null);
  const ensureRoom = useCallback(async (title: string, signal?: AbortSignal | null) => {
    signal?.throwIfAborted();
    if (activeRoom.current) return activeRoom.current;
    creatingRoom.current ??= create.current(title, signal).then((room) => {
      activeRoom.current = room;
      return room;
    }).finally(() => { creatingRoom.current = null; });
    const room = await creatingRoom.current;
    signal?.throwIfAborted();
    return room;
  }, []);
  const [preference, setPreference] = useState(initialPreference);
  const { data: extSettings } = useExtensionSettings();
  const userId = useAuthStore((state) => state.user?.id);
  const queryClient = useQueryClient();
  const userIdRef = useRef(userId);
  userIdRef.current = userId;
  const queryClientRef = useRef(queryClient);
  queryClientRef.current = queryClient;
  const uiRef = useRef(ui);
  uiRef.current = ui;
  const openSettings = useSettingsViewStore((state) => state.open);
  const skillsQuery = useQuery({
    queryKey: ["workbench", userId, "runtime/skills"],
    queryFn: ({ signal }) => fetchSkills(signal),
    staleTime: 30_000,
    retry: false,
  });
  const extCatalogQuery = useQuery({
    queryKey: ["workbench", userId, "extensions"],
    queryFn: ({ signal }) => fetchExtensionsCatalog(signal),
    staleTime: 30_000,
    retry: false,
  });
  const skills = skillsQuery.data?.items ?? [];
  const enabledExtensionCount =
    extCatalogQuery.data?.enabled_top_level_count ?? skillsQuery.data?.enabled_count ?? 0;
  const [selectedSkills, setSelectedSkills] = useState<SelectedSkillChip[]>([]);
  const [pendingWorkspacePath, setPendingWorkspacePath] = useState<string | null>(null);
  const pendingWorkspaceRef = useRef<string | null>(null);
  pendingWorkspaceRef.current = pendingWorkspacePath;
  const [composerPaused, setComposerPaused] = useState(false);
  const [discoveryDismissSignal, setDiscoveryDismissSignal] = useState(0);
  const discovery = useDiscoveryDismissal(extCatalogQuery.data?.discovered);
  const defaultPermissionLevel: PermissionLevel = extSettings?.default_permission_level ?? 3;
  const permissionLevel: PermissionLevel = preference?.permission_level ?? defaultPermissionLevel;
  const artifactPanelId = useArtifactPanelStore((state) => state.artifactId);
  const artifactPanelRoom = useArtifactPanelStore((state) => state.roomId);
  const pendingRevertPrompt = useArtifactPanelStore((state) => state.pendingRevertPrompt);
  useEffect(() => {
    useArtifactPanelStore.getState().setPermissionLevel(permissionLevel);
  }, [permissionLevel]);
  const roomForArtifacts = activeRoom.current ?? initialRoom;
  const roomArtifactsQuery = useQuery({
    queryKey: ["workbench", userId, "room-artifacts", roomForArtifacts],
    enabled: Boolean(roomForArtifacts),
    queryFn: ({ signal }) => fetchRoomArtifacts(roomForArtifacts!, signal),
    staleTime: 10_000,
    retry: false,
  });
  const roomArtifacts = roomArtifactsQuery.data?.items ?? [];
  const [justUpdatedArtifactId, setJustUpdatedArtifactId] = useState<string | null>(null);
  const [includeRecent, setIncludeRecent] = useState(true);
  const [preferFast, setPreferFast] = useState(false);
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
  const defaultModel = catalog?.find((entry) => entry.id === runtimeChoice?.model);
  const followsDefault = preference?.model === DEFAULT_CLI_MODEL_PREFERENCE;
  const legacyModel = preference && !preference.model && defaultModel && !defaultModel.efforts.includes(preference.effort)
    ? catalog?.find((entry) => entry.id === runtimeChoice?.legacy_model && entry.efforts.includes(preference.effort))
    : undefined;
  const model = (followsDefault ? undefined : preference?.model) ?? legacyModel?.id ?? defaultModel?.id;
  const defaultSelected = followsDefault || (!preference?.model && !legacyModel);
  const selectedModel = catalog?.find((item) => item.id === model);
  const fast = engine === "codex" && selectedModel?.fast === true && preferFast;
  const savedEffort = followsDefault && selectedModel && preference && !selectedModel.efforts.includes(preference.effort)
    ? undefined : preference?.effort;
  const effort = savedEffort ?? selectedModel?.default_effort ??
    (selectedModel?.efforts.includes("medium") ? "medium" : selectedModel?.efforts[0]) ?? "medium";
  const ready = !checking && !doctorError && !!runtimeChoice &&
    (!catalog?.length || selectedModel?.efforts.includes(effort) === true);
  const desktop = useDesktopShell();
  const guideOpen = useSetupGuideStore((state) => state.open);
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
  const [liveUsage, setLiveUsage] = useState<ReadonlyMap<string, TokenUsage>>(() => new Map());
  const refreshTokenUsage = useRefreshTokenUsage();
  const usageSaved = useRef<(messageId: string, usage: TokenUsage) => void>(() => {});
  usageSaved.current = (messageId, usage) => {
    setLiveUsage((saved) => new Map(saved).set(messageId, usage));
    void refreshTokenUsage();
  };
  const draft = useRef<(text: string, remainder?: string) => boolean>(() => false);
  const refreshRef = useRef(refresh);
  refreshRef.current = refresh;
  const onArtifactToolDoneRef = useRef<(roomId: string) => void>(() => {});
  onArtifactToolDoneRef.current = (roomId: string) => {
    void queryClient.invalidateQueries({ queryKey: ["workbench", userId, "chat-workspace", roomId] });
    void fetchRoomArtifacts(roomId)
      .then((res) => {
        queryClient.setQueryData(["workbench", userId, "room-artifacts", roomId], res);
        const latest = res.items[0];
        if (latest) {
          setJustUpdatedArtifactId(latest.id);
          useArtifactPanelStore.getState().openArtifact(roomId, latest.id, { auto: true });
        }
      })
      .catch(() => {});
  };
  const clearSelectedSkillsRef = useRef<() => void>(() => {});
  clearSelectedSkillsRef.current = () => setSelectedSkills([]);
  const onTurnDoneRef = useRef<(roomId: string) => void>(() => {});
  onTurnDoneRef.current = (roomId: string) => {
    void queryClient.invalidateQueries({ queryKey: ["workbench", userId, "pseudonym-map", roomId] });
    void queryClient.invalidateQueries({ queryKey: ["workbench", userId, "chat-workspace", roomId] });
    void queryClient.invalidateQueries({ queryKey: ["workbench", userId, "extensions"] });
  };
  const runKey = useRef<string | null>(null);
  const stoppingForQueue = useRef<string | null>(null);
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
            room = await ensureRoom(last.content.trim(), init.signal);
            const chosenFolder = pendingWorkspaceRef.current;
            if (chosenFolder) {
              pendingWorkspaceRef.current = null;
              setPendingWorkspacePath(null);
              try {
                const switched = await switchChatWorkspace(room, {
                  path: chosenFolder,
                  confirm_cloud_sync: true,
                });
                queryClientRef.current.setQueryData(
                  ["workbench", userIdRef.current, "chat-workspace", room],
                  switched.workspace,
                );
                void queryClientRef.current.invalidateQueries({
                  queryKey: ["workbench", userIdRef.current, "workspaces/recent"],
                });
                void queryClientRef.current.invalidateQueries({ queryKey: ["conversations"] });
              } catch (wsErr) {
                setError(
                  new Error(
                    wsErr instanceof Error
                      ? uiRef.current(wsErr.message)
                      : uiRef.current("이 폴더는 워크스페이스로 선택할 수 없습니다"),
                  ),
                );
              }
            }
          } catch (reason) {
            if (!init.signal?.aborted) draft.current(pick.original || last.content, pick.remainder);
            throw reason;
          }
          init.signal?.throwIfAborted();
          if (pick.savePreference) {
            const next: CliChatPreference = {
              engine: pick.engine,
              effort: pick.effort,
              model: pick.preferenceModel,
              ...(pick.explicitPermissionLevel
                ? { permission_level: pick.explicitPermissionLevel }
                : {}),
            };
            setPreference(next);
            persistPreference(room, next);
          }
          const attempt = crypto.randomUUID();
          let issued: string | null = null;
          let counted = false;
          const recordSavedTurn = () => {
            if (counted || runKey.current !== attempt) return;
            counted = true;
            setRecentTurns((turns) => Math.min(RECENT_LIMIT, turns + 1));
          };
          // Updates apply only while this attempt is still the one on screen.
          const update = (change: (run: CurrentRun) => CurrentRun) =>
            track.current((run) =>
              run.room === room && runKey.current === attempt ? change(run) : run,
            );
          const recover = (deliveryUnknown: boolean, detail?: string) => ({
            text: pick.original || last.content,
            submitted: pick.text,
            remainder: pick.remainder,
            deliveryUnknown,
            detail,
          });
          runKey.current = attempt;
          const { engine, effort, model, fast, recentLimit } = pick;
          setCurrent({
            room, run: null, engine, destination: { engine, effort, model, fast, recentLimit }, phase: "accepted",
            startedAt: Date.now(),
          });
          init.signal?.addEventListener("abort", () => {
            update((run) =>
              BUSY.has(run.phase) && run.phase !== "stopping" ? { ...run, phase: "stopping" } : run,
            );
            // The result of the stop comes from the server's feed; without a run id or a closed
            // phase in time, say that it could not be confirmed instead of guessing.
            const settle = (phase: CliPhase | null) => {
              if (phase === "saved") recordSavedTurn();
              const needsRecovery = phase !== "saved" && pick.original && runKey.current === attempt &&
                stoppingForQueue.current !== attempt &&
                !draft.current(pick.original, pick.remainder);
              update((run) =>
                run.phase !== "stopping"
                  ? run
                  : {
                      ...run,
                      phase: phase ?? "stopped",
                      unconfirmed: !phase,
                      question: undefined,
                      pageRequest: undefined,
                      recovery: needsRecovery ? recover(true) : run.recovery,
                    },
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
            if (status.type === "done") {
              recordSavedTurn();
              if (status.messageId && status.usage) usageSaved.current(status.messageId, status.usage);
            }
            if (status.type === "error" && pick.original && runKey.current === attempt)
              draft.current(pick.original, pick.remainder);
            update((run) => {
              if (run.phase === "stopping") return run;
              switch (status.type) {
                case "start":
                  return {
                    ...run,
                    run: status.run,
                    phase: "connecting",
                    followup: status.followup,
                    ...(status.fallbackLevel
                      ? { fallbackLevel: status.fallbackLevel as PermissionLevel }
                      : {}),
                    comparison: status.preparedInput === undefined ? undefined : {
                      id: attempt,
                      original: pick.text,
                      masked: status.preparedInput,
                    },
                    inputDisplayLimited: status.inputDisplayLimited,
                  };
                case "text":
                  // The runner only continues after a page decision, so a pending card is settled.
                  return { ...run, phase: "running", pageRequest: undefined };
                case "page_request":
                  return { ...run, phase: "running", pageRequest: status.request };
                case "page_request_closed":
                  return run.pageRequest?.id === status.id ? { ...run, pageRequest: undefined } : run;
                case "page_read": {
                  const others = (run.pages ?? []).filter((page) => page.id !== status.page.id);
                  return {
                    ...run,
                    pageRequest: run.pageRequest?.id === status.page.id ? undefined : run.pageRequest,
                    pages: [...others, status.page],
                  };
                }
                case "question":
                  return { ...run, phase: "running", question: status.question };
                case "question_cancelled":
                  return run.question?.id === status.id ? { ...run, question: undefined } : run;
                case "tool_request":
                  return { ...run, phase: "running", toolRequest: status.request };
                case "tool_request_closed":
                  return run.toolRequest?.id === status.id ? { ...run, toolRequest: undefined } : run;
                case "tool_activity":
                  if (status.activity.tool === "create_artifact" && status.activity.status === "done") {
                    onArtifactToolDoneRef.current(room);
                  }
                  return {
                    ...run,
                    toolActivities: [...(run.toolActivities ?? []), status.activity],
                  };
                case "saving":
                  return { ...run, phase: "saving" };
                case "done":
                  onTurnDoneRef.current(room);
                  return {
                    ...run,
                    phase: "saved",
                    question: undefined,
                    pageRequest: undefined,
                    toolRequest: undefined,
                    usage: status.usage,
                  };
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
                ...(pick.pageTool && (pick.engine === "codex" || pick.engine === "agy") ? { page_tool: true } : {}),
                permission_level: pick.permissionLevel,
                ...(pick.skillIds?.length ? { skill_ids: pick.skillIds } : {}),
                allow_external: true,
                protected: false,
              }),
            });
          } catch (reason) {
            if (!init.signal?.aborted) {
              update((run) => ({ ...run, phase: "failed", recovery: recover(true) }));
              if (pick.original && runKey.current === attempt) draft.current(pick.original, pick.remainder);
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
            // 503 is the runner check refusing: it may have changed outside the app (update, sign-out).
            if (res.status === 503) refreshRef.current();
            if (runKey.current === attempt) draft.current(pick.original || last.content, pick.remainder);
            throw new Error(message);
          }
          if (!pick.fromQueue) clearSelectedSkillsRef.current();
          return new Response(cliEventStream(res.body, run.threadId, run.runId, onStatus), {
            headers: { "Content-Type": "text/event-stream" },
          });
        },
      }),
    [ensureRoom, initialRoom, persistPreference],
  );
  useEffect(
    () => () => {
      submitted.current = null;
      agent.abortRun();
    },
    [agent],
  );

  const [{ adapters, historyTimes, historyUsage }] = useState(() => {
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
    const historyUsage = new Map<string, TokenUsage>();
    history.forEach((message, index) => {
      const usage = message.role === "assistant" ? parseTokenUsage(message.usage) : undefined;
      if (usage) historyUsage.set("history-" + index, usage);
    });
    return { adapters: { history: adapter }, historyTimes, historyUsage };
  });
  const latestUsage = current?.phase === "saved" ? current.usage : undefined;
  const replyUsage = useMemo(
    () => ({
      byId: liveUsage.size ? new Map([...historyUsage, ...liveUsage]) : historyUsage,
      latest: latestUsage,
    }),
    [historyUsage, liveUsage, latestUsage],
  );
  const runtime = useAgUiRuntime({ agent, adapters, onError: setError });
  draft.current = (text, remainder) => {
    const composer = runtime.thread.composer;
    const current = composer.getState().text;
    if (current && current !== text && current !== remainder) return false;
    composer.setText(text);
    return true;
  };

  const schedule = useScheduleComposer();
  const [plan, setPlan] = useState<InitialInputPlan | null>(null);
  const [preparing, setPreparing] = useState(false);
  const preparingNow = useRef(false);

  const pendingFixPrompt = useArtifactPanelStore((state) => state.pendingFixPrompt);
  useEffect(() => {
    if (!pendingFixPrompt) return;
    const prompt = useArtifactPanelStore.getState().consumeFixPrompt();
    if (prompt) {
      const existing = runtime.thread.composer.getState().text;
      runtime.thread.composer.setText(existing ? `${existing}\n${prompt}` : prompt);
      document.getElementById("cli-message-input")?.focus({ preventScroll: true });
    }
  }, [pendingFixPrompt, runtime]);

  useEffect(() => {
    if (!pendingRevertPrompt) return;
    const prompt = useArtifactPanelStore.getState().consumeRevertPrompt();
    if (prompt) {
      const existing = runtime.thread.composer.getState().text;
      runtime.thread.composer.setText(existing ? `${prompt}\n${existing}` : prompt);
      document.getElementById("cli-message-input")?.focus({ preventScroll: true });
    }
  }, [pendingRevertPrompt, runtime]);

  function send(
    text: string,
    destination: InputDestination,
    selection?: Submission["selection"],
    original?: string,
    remainder?: string,
    fromQueue = false,
    queuedSkillIds?: string[],
  ) {
    const composer = runtime.thread.composer;
    if (!fromQueue) {
      discovery.dismissShown();
      setDiscoveryDismissSignal((n) => n + 1);
    }
    submitted.current = {
      ...destination,
      text,
      selection,
      original,
      remainder,
      liveInput: available.some(
        (item) => item.id === destination.engine && item.live_input === true,
      ),
      pageTool: available.some(
        (item) => item.id === destination.engine && item.page_tool === true,
      ),
      savePreference: !activeRoom.current || !preference || preferenceError,
      preferenceModel: defaultSelected && destination.engine === engine && destination.model === model
        ? DEFAULT_CLI_MODEL_PREFERENCE : destination.model ?? undefined,
      permissionLevel,
      explicitPermissionLevel: preference?.permission_level ?? undefined,
      skillIds: fromQueue ? (queuedSkillIds ?? []) : selectedSkills.map((s) => s.id),
      fromQueue,
    };
    if (fromQueue) runtime.thread.append(text);
    else {
      composer.setText(text);
      composer.send();
      if (remainder) draft.current(remainder);
    }
  }

  function canStartQueued(destination: InputDestination) {
    if (preparingNow.current || submitted.current || busy || runtime.thread.getState().isRunning || checking || doctorError) return false;
    const runner = available.find((item) => item.id === destination.engine);
    const selected = runner?.models?.find((item) => item.id === destination.model);
    return Boolean(runner && (!runner.models?.length || selected?.efforts.includes(destination.effort)) &&
      (!destination.fast || selected?.fast));
  }

  function sendQueued(item: QueuedCliMessage, text: string, selection?: Submission["selection"]) {
    if (!canStartQueued(item.destination)) return false;
    send(text, item.destination, selection, text, undefined, true, item.skillIds);
    return true;
  }

  async function prepareInput(
    onOrdinary: () => void,
    explicitMessage?: string,
    attachments = "",
    attachmentFileIds: string[] = [],
    clearAttachments?: () => void,
    sendAsOrdinary?: () => void,
    allowScheduleText = false,
  ): Promise<"sent" | "plan" | void> {
    const composer = runtime.thread.composer;
    const typed = composer.getState().text;
    const source = withAttachments(typed, attachments);
    const typedLength = Array.from(typed.trim()).length;
    const scheduleCandidate =
      explicitMessage === undefined &&
      typedLength <= 8000 &&
      isScheduleComposerCandidate(typed);
    const running = busy || submitted.current || runtime.thread.getState().isRunning;
    if (!source.trim() || preparingNow.current || (running && !scheduleCandidate)) return;
    if (explicitMessage !== undefined && explicitMessage !== typed) return;
    preparingNow.current = true;
    setPreparing(true);
    setInputError(null);
    try {
      const roomForInput = () => ensureRoom((typed || source).slice(0, 80));
      if (scheduleCandidate) {
        const intercepted = await schedule.intercept(
          typed,
          roomForInput,
          () => {
            if (composer.getState().text === typed) composer.setText("");
            clearAttachments?.();
          },
          {
            attachmentIds: attachmentFileIds.slice(0, 5),
            onSendAsOrdinary:
              sendAsOrdinary ??
              (() => {
                onOrdinary();
                document.getElementById("cli-message-input")?.focus({ preventScroll: true });
              }),
          },
        );
        if (!intercepted) onOrdinary();
        return;
      }
      const length = Array.from(source).length;
      if (length > FULL_DRAFT_LIMIT)
        throw new Error("초안은 최대 32,000자까지 검사할 수 있습니다.");
      if (composer.getState().text !== typed || !ready) return;
      const destination: InputDestination = {
        engine,
        effort,
        model,
        fast,
        recentLimit: includeRecent ? recentTurns : 0,
        ...(allowScheduleText ? { allowScheduleText: true } : {}),
      };
      if (length <= CLI_TEXT_LIMIT) {
        send(source.trim(), destination, undefined, source);
        return "sent";
      }
      const preview = await planCliInput(await roomForInput(), source, destination);
      if (composer.getState().text === source) setPlan(preview);
      return "plan";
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
      plan.fast !== fast ||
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
  const title = useRef<HTMLParagraphElement>(null);
  const viewport = useRef<HTMLDivElement>(null);
  const composerViewport = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const messages = viewport.current;
    const composer = composerViewport.current;
    if (!messages || !composer || typeof ResizeObserver === "undefined") return;
    // WebKit only reserves the gutter on the scrolling element with styled scrollbars.
    const alignComposer = () => {
      const gutter = messages.hidden ? 0 : Math.max(0, composer.clientWidth - messages.clientWidth);
      composer.style.paddingInlineEnd = `${gutter}px`;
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

  function showQueuedInput(run: string, comparison: CliInputComparison) {
    setCurrent((current) => current?.run === run ? { ...current, comparison } : current);
  }

  const runStatus = current && (
    <div className="text-meta text-muted-foreground ml-auto flex min-w-0 items-center gap-2">
      <p ref={title} tabIndex={-1} className="min-w-0 truncate" title={ui(chatLabel(current))}>
        {ui(chatLabel(current))}
      </p>
    </div>
  );
  const activity = current && (
    <RunActivity key={current.startedAt ?? "run"} runner={runnerLabel(current.engine)} step={runStep(current)}
      startedAt={current.startedAt ?? 0} canOpen={canOpen} viewing={viewing} opener={opener}
      onOpen={() => {
        useFilePreviewStore.getState().guard(() => {
          useFilePreviewStore.getState().reset();
          useSourcesPanelStore.getState().close();
          setViewing(true);
        });
      }} />
  );

  const empty = !activeRoom.current && !current && !savedMessages.length;
  return (
    <AssistantRuntimeProvider runtime={runtime}>
      {toolbar && createPortal(
        <CliOutboundReview
          comparison={current?.comparison}
          limited={current?.inputDisplayLimited}
          preparing={current?.phase === "accepted"}
          engine={current ? runnerLabel(current.engine) : undefined}
        />,
        toolbar,
      )}
      <ThreadPrimitive.Root
        data-unsaved-draft={busy || Boolean(current?.recovery) || undefined}
        className={`flex min-h-0 min-w-0 flex-1 flex-col ${empty ? "justify-center overflow-y-auto" : ""}`}
      >
        <ThreadPrimitive.Viewport
          ref={viewport}
          role="region"
          data-workspace-messages
          aria-label={ui("채팅 메시지")}
          tabIndex={0}
          scrollToBottomOnRunStart={false}
          hidden={empty}
          className={`${layout.scrollGutter} focus-visible:outline-ring min-h-0 min-w-0 flex-1 overflow-y-auto overscroll-contain py-4 focus-visible:outline-2 focus-visible:-outline-offset-2`}
        >
          <div data-reading-column="messages" className={`${layout.readingColumn} space-y-4`}>
            {!empty && children}
            <ReplyUsageContext.Provider value={replyUsage}>
              <RoomTimeline room={roomForArtifacts} saved={savedMessages} historyTimes={historyTimes} activity={activity} />
            </ReplyUsageContext.Provider>
            {roomArtifacts.length > 0 && roomForArtifacts && (
              <div className="grid gap-2">
                {roomArtifacts.map((art) => {
                  const isOpen = artifactPanelRoom === roomForArtifacts && artifactPanelId === art.id;
                  return (
                    <ArtifactCard
                      key={art.id}
                      artifact={art}
                      justUpdated={justUpdatedArtifactId === art.id}
                      panelOpen={isOpen}
                      onTogglePanel={() => {
                        if (isOpen) {
                          useArtifactPanelStore.getState().requestClose();
                        } else {
                          const invoker =
                            document.activeElement instanceof HTMLElement
                              ? document.activeElement
                              : null;
                          useFilePreviewStore.getState().guard(() => {
                            useArtifactPanelStore
                              .getState()
                              .requestOpen(roomForArtifacts, art.id, { invoker });
                          }, undefined, "preview");
                        }
                      }}
                    />
                  );
                })}
              </div>
            )}
            {(() => {
              const showUiMessages = (current?.toolActivities ?? [])
                .filter((a) => a.tool === "show_ui" && a.status === "done")
                .flatMap((a) => {
                  if (typeof a.detail !== "object" || a.detail === null) return [];
                  const detail = a.detail as { messages?: unknown; surface?: unknown };
                  if (Array.isArray(detail.messages)) return detail.messages;
                  if (detail.surface) return [detail.surface];
                  return [];
                })
                .filter(
                  (s): s is Record<string, unknown> & { version: string } =>
                    typeof s === "object" &&
                    s !== null &&
                    typeof (s as { version?: unknown }).version === "string",
                );
              if (!showUiMessages.length) return null;
              return <A2uiSurfaces messages={showUiMessages} />;
            })()}
            {widgets}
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
        <WorkspaceChatSlot />
        <footer ref={composerViewport} data-workspace-footer="chat"
          className={`${empty ? "max-h-full" : `${layout.chatFooter} max-h-[65%]`} ${layout.scrollGutter} shrink-0 overflow-y-auto overscroll-contain`}>
          <div data-reading-column="composer" className={`${layout.readingColumn} min-w-0 space-y-2 py-2`}>
            <ThreadPrimitive.ScrollToBottom
              asChild
              behavior="instant"
              onClick={() => viewport.current?.focus({ preventScroll: true })}
            >
              <Button size="compact" variant="outline" className="mx-auto flex disabled:hidden">{ui("최신 메시지로 이동")}
              </Button>
            </ThreadPrimitive.ScrollToBottom>
            <ConfirmDialog
              open={!!pending}
              onOpenChange={(open) => { if (!open) stay(); }}
              title={ui("실행을 중단하고 이동")}
              description={ui("이 채팅을 나가면 실행 연결이 종료됩니다.")}
              cancelLabel={ui("이 방에 머물기")}
              confirmLabel={ui("실행을 중단하고 이동")}
              destructive
              onConfirm={() => {
                const navigate = take();
                runtime.thread.cancelRun();
                navigate?.();
              }}
            />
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
                  const recovery = current.recovery!;
                  if (!draft.current(recovery.text, recovery.remainder)) {
                    const composer = runtime.thread.composer;
                    const existing = composer.getState().text;
                    composer.setText(recovery.submitted + "\n" + existing);
                  }
                  setCurrent((run) => run?.recovery === recovery ? { ...run, recovery: undefined } : run);
                  document.getElementById("cli-message-input")?.focus({ preventScroll: true });
                }}>{ui("초안으로 돌아가기")}</Button>
              </section>
            )}
            {current?.phase === "failed" && !current.run && engine && (
              <Button type="button" variant="outline" onClick={refresh}>{ui("실행 환경 점검")}
              </Button>
            )}
            {empty && ready && <p className="text-meta text-muted-foreground flex items-center gap-1.5 px-2">
              <span className="bg-status-success size-1.5 rounded-full" aria-hidden="true" />{ui("{0} 연결됨", [runnerLabel(engine)])}
            </p>}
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
                          : ui("Claude Code, Codex 또는 Antigravity CLI를 연결하면 채팅을 시작할 수 있습니다.")}
                    </p>
                    {desktop ? !guideOpen && (
                      <Button type="button" size="compact" variant="outline" className="mt-1 mr-1" data-setup-guide-opener
                        onClick={(event) => useSetupGuideStore.getState().show({ invoker: event.currentTarget })}>
                        {ui("실행기 연결")}
                      </Button>
                    ) : engines
                      .filter((r) => !r.available)
                      .map((r) => isCliAccount(r.id) ? (
                        <div className="mt-1 flex min-w-0 flex-wrap items-baseline gap-x-2" key={r.id}>
                          <span className="text-foreground font-medium">{r.label}</span>
                          <CliConnect runtime={{ ...r, id: r.id }} className="text-meta flex-1" />
                        </div>
                      ) : (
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
            {(() => {
              const bannerEligible = empty && ready && !guideOpen && !busy;
              return bannerEligible ? (
                <DiscoveryBanner
                  eligible={true}
                  paused={composerPaused}
                  dismissSignal={discoveryDismissSignal}
                  onShownChange={discovery.setCardShown}
                />
              ) : null;
            })()}
            {current?.toolActivities?.length ? (
              <CliToolActivityList activities={current.toolActivities} room={current.room} />
            ) : null}
            {current?.run && current.toolRequest && busy && (
              <CliToolRequest
                key={current.toolRequest.id}
                request={current.toolRequest}
                runner={runnerLabel(current.engine)}
                room={current.room}
                run={current.run}
                disabled={!live || current.phase === "stopping"}
                onDecided={() =>
                  setCurrent((value) =>
                    value?.run === current.run && value.toolRequest?.id === current.toolRequest?.id
                      ? { ...value, toolRequest: undefined }
                      : value,
                  )
                }
              />
            )}
            {current?.pages?.length ? (
              <CliPageReads pages={current.pages} disabled={!live || current.phase === "stopping"}
                loginEndpoint={current.run
                  ? `/api/workbench/runtime/rooms/${current.room}/cli-runs/${current.run}/page-logins`
                  : undefined} />
            ) : null}
            {current?.run && current.pageRequest && busy && (
              <CliPageRequest
                key={current.pageRequest.id}
                request={current.pageRequest}
                runner={runnerLabel(current.engine)}
                endpoint={`/api/workbench/runtime/rooms/${current.room}/cli-runs/${current.run}/page-requests`}
                disabled={!live || current.phase === "stopping"}
                onDecided={() =>
                  setCurrent((value) =>
                    value?.run === current.run && value.pageRequest?.id === current.pageRequest?.id
                      ? { ...value, pageRequest: undefined }
                      : value,
                  )
                }
              />
            )}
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
            <Composer
              engines={available}
              connectable={engines.filter((r): r is RuntimeInfo & { id: CliAccountEngine } =>
                !r.available && r.installed && isCliAccount(r.id))}
              engine={engine}
              model={model}
              defaultSelected={defaultSelected}
              effort={effort}
              permissionLevel={permissionLevel}
              defaultPermissionLevel={defaultPermissionLevel}
              fallbackLevel={
                current?.fallbackLevel ??
                (() => {
                  const modes = runtimeChoice?.reported_permission_modes;
                  if (!modes || !modes.length || !["claude", "codex", "agy"].includes(engine)) {
                    return null;
                  }
                  const lowered = new Set(modes.map((m) => m.toLowerCase()));
                  const hasAuto = ["dontask", "auto", "acceptedits", "on-failure"].some((m) =>
                    lowered.has(m),
                  );
                  const hasAsk = ["manual", "on-request", "default", "untrusted"].some((m) =>
                    lowered.has(m),
                  );
                  const hasRead = ["plan", "read-only", "readonly"].some((m) => lowered.has(m));
                  if (permissionLevel >= 3 && !hasAuto) {
                    if (hasAsk) return 2 as PermissionLevel;
                    if (hasRead) return 1 as PermissionLevel;
                  }
                  if (permissionLevel === 2 && !hasAsk && hasRead) return 1 as PermissionLevel;
                  return null;
                })()
              }
              onPermissionLevel={(nextLevel) =>
                choosePreference({
                  engine,
                  model: defaultSelected ? DEFAULT_CLI_MODEL_PREFERENCE : model,
                  effort,
                  permission_level: nextLevel,
                })
              }
              skills={skills}
              extensionCount={enabledExtensionCount}
              selectedSkills={selectedSkills}
              onSelectSkill={(skill) =>
                setSelectedSkills((prev) =>
                  prev.some((item) => item.id === skill.id)
                    ? prev
                    : [...prev, { id: skill.id, name: skill.name }],
                )
              }
              onRemoveSkill={(id) =>
                setSelectedSkills((prev) => prev.filter((item) => item.id !== id))
              }
              onClearSkills={() => setSelectedSkills([])}
              onComposerPauseChange={setComposerPaused}
              onOpenSettings={() => openSettings("extensions", null)}
              fast={fast}
              onFast={setPreferFast}
              ready={ready}
              checking={checking}
              busy={busy}
              current={current}
              room={activeRoom.current}
              pendingWorkspacePath={pendingWorkspacePath}
              onPendingWorkspacePathChange={setPendingWorkspacePath}
              resolveFileRoom={() => ensureRoom(ui("파일 가명 사본과 복원"))}
              resolveWebRoom={() => ensureRoom(runtime.thread.composer.getState().text.slice(0, 80) || ui("웹 페이지 확인"))}
              queueMemory={queueMemory}
              canStartQueued={canStartQueued}
              sendQueued={sendQueued}
              stopRun={() => {
                stoppingForQueue.current = runKey.current;
                runtime.thread.cancelRun();
              }}
              recentTurns={recentTurns}
              includeRecent={includeRecent}
              onRecent={setIncludeRecent}
              onEngine={(id) => {
                const next = available.find((item) => item.id === id);
                const item = next?.models?.find((entry) => entry.id === next.model);
                choosePreference({
                  engine: id,
                  model: DEFAULT_CLI_MODEL_PREFERENCE,
                  effort: item?.default_effort ?? item?.efforts[0] ?? effort,
                  ...(preference?.permission_level ? { permission_level: preference.permission_level } : {}),
                });
              }}
              onModel={(id) => {
                const item = id ? catalog?.find((entry) => entry.id === id) : defaultModel;
                if (item) choosePreference({
                  engine,
                  model: id || DEFAULT_CLI_MODEL_PREFERENCE,
                  effort: item.efforts.includes(effort) ? effort : item.default_effort ?? item.efforts[0] ?? effort,
                  ...(preference?.permission_level ? { permission_level: preference.permission_level } : {}),
                });
              }}
              onEffort={(value) => choosePreference({
                engine,
                model: defaultSelected ? DEFAULT_CLI_MODEL_PREFERENCE : model,
                effort: value,
                ...(preference?.permission_level ? { permission_level: preference.permission_level } : {}),
              })}
              preparing={preparing}
              plan={plan}
              onClosePlan={() => setPlan(null)}
              onConfirmFragment={confirmFragment}
              onSubmit={prepareInput}
              onQueued={showQueuedInput}
              runStatus={runStatus}
            />
            {empty && children}
          </div>
        </footer>
      </ThreadPrimitive.Root>
    </AssistantRuntimeProvider>
  );
}

function Composer({
  engines,
  connectable,
  engine,
  model,
  defaultSelected,
  effort,
  permissionLevel,
  defaultPermissionLevel,
  fallbackLevel,
  onPermissionLevel,
  skills,
  extensionCount,
  selectedSkills,
  onSelectSkill,
  onRemoveSkill,
  onClearSkills,
  onComposerPauseChange,
  onOpenSettings,
  fast,
  onFast,
  ready,
  checking,
  busy,
  current,
  room,
  pendingWorkspacePath,
  onPendingWorkspacePathChange,
  resolveFileRoom,
  resolveWebRoom,
  queueMemory,
  canStartQueued,
  sendQueued,
  stopRun,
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
  onQueued,
  runStatus,
}: {
  engines: RuntimeInfo[];
  connectable: (RuntimeInfo & { id: CliAccountEngine })[];
  engine: string;
  model?: string;
  defaultSelected: boolean;
  effort: Effort;
  permissionLevel: PermissionLevel;
  defaultPermissionLevel: PermissionLevel;
  fallbackLevel?: PermissionLevel | null;
  onPermissionLevel: (level: PermissionLevel) => void;
  skills: SkillItem[];
  extensionCount: number;
  selectedSkills: SelectedSkillChip[];
  onSelectSkill: (skill: SkillItem) => void;
  onRemoveSkill: (id: string) => void;
  onClearSkills: () => void;
  onComposerPauseChange: (paused: boolean) => void;
  onOpenSettings: () => void;
  fast: boolean;
  onFast: (enabled: boolean) => void;
  ready: boolean;
  checking: boolean;
  busy: boolean;
  current: CurrentRun | null;
  room: string | null;
  pendingWorkspacePath: string | null;
  onPendingWorkspacePathChange: (path: string | null) => void;
  resolveFileRoom: () => Promise<string>;
  resolveWebRoom: () => Promise<string>;
  queueMemory?: CliQueueMemory;
  canStartQueued: (destination: InputDestination) => boolean;
  sendQueued: (item: QueuedCliMessage, text: string, selection?: Submission["selection"]) => boolean;
  stopRun: () => void;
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
  onSubmit: (
    onOrdinary: () => void,
    explicitMessage?: string,
    attachments?: string,
    attachmentFileIds?: string[],
    clearAttachments?: () => void,
    sendAsOrdinary?: () => void,
    allowScheduleText?: boolean,
  ) => Promise<"sent" | "plan" | void>;
  onQueued: (run: string, comparison: CliInputComparison) => void;
  runStatus: ReactNode;
}) {
  const ui = useWorkspaceText();
  const aui = useAui();
  const filePanelId = useId();
  const [showFilePanel, setShowFilePanel] = useState(false);
  const readPage = useCallback(async (url: string) => {
    const target = await resolveWebRoom();
    return apiClient.post<WebSourceResult>(`/workbench/runtime/rooms/${target}/web-sources`, { url });
  }, [resolveWebRoom]);
  const attachments = useComposerAttachments(readPage);
  const dragging = useScreenFileInput(attachments.add, () => document.getElementById("cli-message-input"));
  const [askPages, setAskPages] = useState(false);
  const [plainUrls, setPlainUrls] = useState<string | null>(null);
  const [sendAfterRead, setSendAfterRead] = useState(false);
  const running = useAuiState((s) => s.thread.isRunning);
  const text = useAuiState((s) => s.composer.text);
  const composerCanSend = useAuiState((s) => s.composer.canSend);
  const active = busy || running;
  const fallback = useScheduleFallback(text);
  const localSchedule = isScheduleComposerCandidate(text) && !fallback.ordinary;
  const canEnqueue = active && current?.phase !== "stopping";
  const canInterrupt = !!(running && current?.run && !current.question &&
    (current.phase === "running" || current.phase === "connecting"));
  const queue = useCliMessageQueue({
    room, memory: queueMemory, active, phase: current?.phase, run: current?.run,
    stopUnconfirmed: current?.unconfirmed, canInterrupt: canInterrupt && !preparing,
    live: canInterrupt && !preparing && current?.followup && current.run ? {
      run: current.run,
      destination: current.destination,
      endpoint: `/api/workbench/runtime/rooms/${current.room}/cli-runs/${current.run}/input`,
    } : undefined,
    canStart: (destination) => plan?.source !== text && canStartQueued(destination),
    sendNext: sendQueued,
    stop: stopRun,
    onQueued,
  });
  const readyToSend = active ? canEnqueue : (composerCanSend || attachments.ready) && (ready || localSchedule);
  const pending = preparing || queue.sendingId !== null;
  const selectedEngine = engines.find((item) => item.id === engine);
  const supportsSkills = selectedEngine?.multi_tool !== false;
  const enabledSkillIds = useMemo(
    () => new Set(skills.filter((s) => s.enabled).map((s) => s.id)),
    [skills],
  );
  const hasBlockedSkillChip = selectedSkills.some(
    (chip) => !supportsSkills || !enabledSkillIds.has(chip.id),
  );
  useEffect(() => {
    onComposerPauseChange(text.trim().length > 0);
  }, [text, onComposerPauseChange]);
  const slashCommands = useMemo(
    () => [
      { id: "settings", name: "settings", description: ui("확장 및 설정 열기"), template: "" },
      { id: "clear", name: "clear", description: ui("입력 지우기"), template: "" },
    ],
    [ui],
  );
  const slashQuery = !active && !pending ? extractSlashQuery(text) : null;
  const [slashIndex, setSlashIndex] = useState(0);
  const matchedSlashSkills = useMemo(() => {
    if (slashQuery === null || !supportsSkills) return [];
    const q = slashQuery.trim().toLowerCase();
    return skills.filter(
      (s) =>
        s.enabled &&
        (!q ||
          s.id.toLowerCase().includes(q) ||
          s.name.toLowerCase().includes(q) ||
          s.description.toLowerCase().includes(q)),
    );
  }, [slashQuery, supportsSkills, skills]);
  const matchedSlashCommands = useMemo(() => {
    if (slashQuery === null) return [];
    const q = slashQuery.trim().toLowerCase();
    return slashCommands.filter(
      (c) =>
        !q || c.name.toLowerCase().includes(q) || c.description.toLowerCase().includes(q),
    );
  }, [slashQuery, slashCommands]);
  const totalSlashItems = matchedSlashSkills.length + matchedSlashCommands.length;
  useEffect(() => {
    setSlashIndex((idx) => (totalSlashItems === 0 ? 0 : Math.min(idx, totalSlashItems - 1)));
  }, [totalSlashItems]);
  const pickSlashSkill = (skill: SkillItem) => {
    onSelectSkill(skill);
    aui.composer.setText(stripTrailingSlashToken(text));
    setSlashIndex(0);
  };
  const pickSlashCommand = (cmd: { name: string; description: string; template: string }) => {
    aui.composer.setText(stripTrailingSlashToken(text));
    setSlashIndex(0);
    if (cmd.name === "settings") onOpenSettings();
    if (cmd.name === "clear") {
      aui.composer.setText("");
      onClearSkills();
    }
  };
  const review =
    plan?.source === text &&
    plan.engine === engine &&
    plan.effort === effort &&
    plan.model === model &&
    plan.fast === fast &&
    plan.recentLimit === (includeRecent ? recentTurns : 0) &&
    ready &&
    !active
      ? plan
      : null;
  const label = runnerLabel(active && current ? current.engine : engine);
  const inputReview = queue.review?.plan ?? review;
  const canSubmit = Boolean((text.trim() || attachments.ready) && !attachments.blocked &&
    !hasBlockedSkillChip && readyToSend && !pending && !inputReview);
  const unreadUrls = draftUrls(text).filter((url) => !attachments.items.some((item) => item.url === url));
  const pageTool = !!engines.find((item) => item.id === engine)?.page_tool;
  const asksBrowser = !pageTool && !draftUrls(text).length && BROWSER_REQUEST.test(text);
  const submitLatest = useRef<
    (explicitMessage?: string, withoutPages?: boolean, allowScheduleText?: boolean) => void
  >(() => {});
  const liveState = useRef({ active, ready, canEnqueue });
  liveState.current = { active, ready, canEnqueue };
  const fallbackRef = useRef(fallback);
  fallbackRef.current = fallback;
  useEffect(() => {
    submitLatest.current = submit;
  });
  // "Read and send" sends once every page is read; a failed read hands the decision back to the user.
  useEffect(() => {
    if (!sendAfterRead) return;
    if (attachments.items.some((item) => item.status === "error")) setSendAfterRead(false);
    else if (attachments.ready && canSubmit) {
      setSendAfterRead(false);
      const bypass = fallbackRef.current.ordinary;
      submitLatest.current(bypass ? text : undefined, true, bypass);
    }
  }, [sendAfterRead, attachments.items, attachments.ready, canSubmit, text]);
  const sendLabel = pending ? ui("입력 확인 중…")
    : localSchedule ? ui("예약 제안 보기")
    : canEnqueue ? ui("대기열에 추가")
    : fallback.ordinary ? ui("{0}로 일반 메시지 보내기", [label || "CLI"])
    : label ? ui("{0}로 보내기", [label]) : ui("CLI에 보내기");
  const protection = selectedEngine?.location === "external" && !localSchedule;
  const scope = localSchedule ? ui("POOKA에서 예약 요청을 확인합니다.")
    : canEnqueue ? ui("대기 메시지는 현재 응답을 저장한 뒤 순서대로 보냅니다.")
    : "";

  function submit(explicitMessage?: string, withoutPages = false, allowScheduleText = false) {
    if (!canSubmit) return;
    const isScheduleFlow = localSchedule && explicitMessage === undefined;
    const bypassSchedule = allowScheduleText || fallback.userBypass || fallback.ordinary;
    // A message that only names a page would reach the runner without it, so offer to read it first.
    if (!canEnqueue && !isScheduleFlow && !withoutPages && plainUrls !== text && unreadUrls.length > 0) {
      setAskPages(true);
      return;
    }
    if (canEnqueue && !isScheduleFlow) {
      const source = aui.composer.getState().text;
      if (source !== text || (explicitMessage !== undefined && explicitMessage !== source)) return;
      const added = queue.add(
        withAttachments(source, attachments.text),
        {
          engine, model, effort, fast,
          recentLimit: includeRecent ? Math.min(RECENT_LIMIT, recentTurns + 1) : 0,
          ...(bypassSchedule ? { allowScheduleText: true } : {}),
        },
        selectedSkills.map((s) => s.id),
      );
      if (added) {
        aui.composer.setText("");
        attachments.removeMany(attachments.ids);
        if (selectedSkills.length) onClearSkills();
      }
      return;
    }
    const sending = attachments.ids;
    const sendingFileChips = attachments.items
      .filter((item) => item.kind === "file" && item.status === "ready" && item.fileId)
      .slice(0, 5);
    const sendingFileChipIds = sendingFileChips.map((item) => item.id);
    const sendingFileIds = sendingFileChips.map((item) => item.fileId!);
    const extra = attachments.text;
    // A long draft is reviewed by range, so its attachments move into the visible draft first.
    if (!isScheduleFlow && extra && Array.from(withAttachments(text, extra)).length > CLI_TEXT_LIMIT) {
      const merged = withAttachments(text, extra);
      aui.composer.setText(merged);
      attachments.removeMany(sending);
      void onSubmit(
        fallback.onOrdinary(),
        explicitMessage !== undefined ? merged : undefined,
        "",
        [],
        undefined,
        undefined,
        bypassSchedule,
      );
      return;
    }
    const submittedText = text;
    const markOrdinary = fallback.onOrdinary();
    void onSubmit(
      markOrdinary,
      explicitMessage,
      extra,
      sendingFileIds,
      () => attachments.removeMany(sendingFileChipIds),
      () => {
        const currentText = aui.composer.getState().text;
        const { active: isBusy, ready: isReady, canEnqueue: canQueueNow } = liveState.current;
        if (currentText === submittedText) {
          fallbackRef.current.bypass(currentText);
          if ((!isBusy && isReady) || canQueueNow) {
            queueMicrotask(() => submitLatest.current(currentText, false, true));
            return;
          }
        }
        document.getElementById("cli-message-input")?.focus({ preventScroll: true });
      },
      bypassSchedule,
    ).then((outcome) => {
      if (outcome) attachments.removeMany(sending);
    });
  }
  return (
    <div
      className="grid gap-1"
      data-unsaved-draft={
        queue.items.length > 0 || attachments.items.length > 0 || Boolean(inputReview) || undefined
      }
    >
      <CliQueuePanel items={queue.items} sendingId={queue.sendingId} canSend={queue.canSend}
        onSend={queue.sendNow} onDrop={queue.drop} />
      <ConfirmDialog
        open={!!queue.interrupt}
        onOpenChange={(open) => { if (!open) queue.cancelInterrupt(); }}
        title={ui("현재 실행을 중단하고 보낼까요?")}
        description={ui("중단이 확인되면 선택한 메시지를 새 요청으로 보냅니다.")}
        cancelLabel={ui("대기 유지")}
        confirmLabel={ui("중단하고 보내기")}
        onConfirm={queue.confirmInterrupt}
      />
      <ComposerPrimitive.Root
        className={`${layout.composer} relative grid min-w-0 gap-1 rounded-lg border p-2 ${dragging ? "ring-ring ring-2" : ""}`}
        onSubmit={(event) => {
          event.preventDefault();
          if (!fallback.detectedOrdinary) submit(fallback.userBypass ? text : undefined, false, fallback.userBypass);
        }}
      >
        <ScreenDropOverlay visible={dragging} />
        {askPages && unreadUrls.length > 0 && (
          <div role="group" aria-label={ui("웹 페이지 함께 보내기")}
            className="bg-muted flex flex-wrap items-center gap-2 rounded-md px-2 py-1.5">
            <p className="text-meta min-w-0 flex-1">
              {ui("메시지의 웹 페이지 {0}개를 내 브라우저에서 읽어 함께 보낼까요?", [unreadUrls.length])}
            </p>
            <Button type="button" size="compact" onClick={() => {
              unreadUrls.forEach((url) => attachments.addPage(url));
              setAskPages(false);
              setSendAfterRead(true);
            }}>{ui("읽고 보내기")}</Button>
            <Button type="button" size="compact" variant="ghost" onClick={() => {
              setPlainUrls(text);
              setAskPages(false);
              submit(fallback.ordinary ? text : undefined, true, fallback.ordinary);
            }}>{ui("주소만 보내기")}</Button>
          </div>
        )}
        <PageSuggestions text={text} attachments={attachments} disabled={pending} />
        {asksBrowser && <p role="status" className="text-meta text-muted-foreground px-1">
          {ui("이 실행기는 브라우저를 직접 열 수 없습니다. 주소를 붙여 넣으면 이 기기에서 읽어 첨부합니다.")}
        </p>}
        <AttachmentChips attachments={attachments} />
        <SkillChipBar
          chips={selectedSkills}
          enabledSkillIds={enabledSkillIds}
          supportsSkills={supportsSkills}
          onRemove={onRemoveSkill}
        />
        <SlashSkillPalette
          query={slashQuery}
          skills={skills}
          commands={slashCommands}
          supportsSkills={supportsSkills}
          activeIndex={slashIndex}
          onSelectSkill={pickSlashSkill}
          onSelectCommand={pickSlashCommand}
        />
        <ComposerPrimitive.Input
          id="cli-message-input"
          className="text-composer-content placeholder:text-muted-foreground min-h-10 max-h-36 w-full min-w-0 resize-none rounded-md bg-transparent px-2 py-2 focus-visible:outline-none"
          aria-label={ui("CLI 입력")}
          aria-describedby={[protection ? "cli-composer-protection" : "", scope ? "cli-composer-scope" : ""].filter(Boolean).join(" ") || undefined}
          cancelOnEscape={false}
          onPaste={(event) => {
            const files = Array.from(event.clipboardData?.files ?? []);
            if (!files.length) return;
            event.preventDefault();
            attachments.add(files);
          }}
          placeholder={ui("에이전트에게 보낼 메시지")}
          submitMode={!active && !fallback.detectedOrdinary && canSubmit && slashQuery === null ? "enter" : "none"}
          onKeyDown={(event) => {
            if (
              event.key === "Backspace" &&
              selectedSkills.length > 0 &&
              !event.nativeEvent.isComposing &&
              event.currentTarget.selectionStart === 0 &&
              event.currentTarget.selectionEnd === 0
            ) {
              event.preventDefault();
              onRemoveSkill(selectedSkills[selectedSkills.length - 1]!.id);
              return;
            }
            if (slashQuery !== null && !event.nativeEvent.isComposing && event.keyCode !== 229) {
              if (event.key === "ArrowDown" && totalSlashItems > 0) {
                event.preventDefault();
                setSlashIndex((idx) => (idx + 1) % totalSlashItems);
                return;
              }
              if (event.key === "ArrowUp" && totalSlashItems > 0) {
                event.preventDefault();
                setSlashIndex((idx) => (idx - 1 + totalSlashItems) % totalSlashItems);
                return;
              }
              if ((event.key === "Enter" || event.key === "Tab") && totalSlashItems > 0) {
                event.preventDefault();
                if (slashIndex < matchedSlashSkills.length) {
                  const chosen = matchedSlashSkills[slashIndex];
                  if (chosen) pickSlashSkill(chosen);
                } else {
                  const cmd = matchedSlashCommands[slashIndex - matchedSlashSkills.length];
                  if (cmd) pickSlashCommand(cmd);
                }
                return;
              }
              if (event.key === "Escape") {
                event.preventDefault();
                aui.composer.setText(stripTrailingSlashToken(text));
                return;
              }
            }
            if (!active || !canSubmit || fallback.detectedOrdinary || event.key !== "Enter" ||
              event.shiftKey || event.nativeEvent.isComposing || event.keyCode === 229) return;
            event.preventDefault();
            submit(fallback.userBypass ? text : undefined, false, fallback.userBypass);
          }}
        />
        {inputReview && (
          <InputPlanReview
            key={inputReview.id}
            plan={inputReview}
            label={queue.review ? runnerLabel(queue.items.find(({ id }) => id === queue.review?.id)?.destination.engine ?? engine) : label}
            onClose={queue.review ? queue.closeReview : onClosePlan}
            onConfirm={queue.review ? queue.confirmReview : onConfirmFragment}
          />
        )}
        <div className="flex min-w-0 flex-wrap items-center justify-between gap-2 px-1 pb-1">
          <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
            <ChatControls
              engines={engines}
              connectable={connectable}
              engine={engine}
              engineLabel={label}
              model={model}
              defaultSelected={defaultSelected}
              onModelChange={onModel}
              effort={effort}
              fast={fast}
              onFastChange={onFast}
              disabled={active || checking || pending}
              extensionCount={extensionCount}
              onEngineChange={onEngine}
              onEffortChange={onEffort}
              recent={recentTurns > 0 ? {
                turns: recentTurns, included: includeRecent, disabled: active || pending, onChange: onRecent,
              } : undefined}
            />
            <PermissionChip
              level={permissionLevel}
              defaultLevel={defaultPermissionLevel}
              fallbackLevel={fallbackLevel}
              disabled={active || checking || pending}
              onChange={onPermissionLevel}
            />
            <WorkspaceChip
              room={room}
              disabled={active || checking || pending}
              pendingPath={pendingWorkspacePath}
              onPendingPathChange={onPendingWorkspacePathChange}
            />
            {protection && <p id="cli-composer-protection" className="text-status-success text-meta flex min-w-0 items-center gap-1">
              <ShieldCheck aria-hidden="true" className="size-3.5 shrink-0" />{ui("탐지한 개인정보를 기기에서 가명처리")}
            </p>}
          </div>
          <div className="ml-auto flex items-center gap-1">
            <AttachmentPicker onFiles={attachments.add} disabled={pending} compact />
            <Button type="button" variant="ghost" size="compact"
              aria-expanded={showFilePanel} aria-controls={filePanelId}
              onClick={() => setShowFilePanel((open) => !open)}>
              <ShieldCheck aria-hidden="true" /> {ui("파일 보호")}
            </Button>
            {running && (
              <ComposerPrimitive.Cancel asChild>
                <Button size="icon" variant="ghost" aria-label={ui("실행 중지")} title={ui("실행 중지")}>
                  <Square aria-hidden="true" />
                </Button>
              </ComposerPrimitive.Cancel>
            )}
            {!inputReview && (
              <Button
                type={fallback.ordinary ? "button" : "submit"}
                onClick={fallback.ordinary ? () => submit(text, false, true) : undefined}
                size={localSchedule ? "sm" : "icon"}
                disabled={!canSubmit}
                aria-label={sendLabel}
                title={sendLabel}
              >
                {localSchedule ? sendLabel : pending
                  ? <LoaderCircle aria-hidden="true" className="motion-safe:animate-spin" />
                  : <ArrowUp aria-hidden="true" />}
              </Button>
            )}
          </div>
        </div>
        <div id={filePanelId} hidden={!showFilePanel} className="border-workspace-divider border-t px-2 pt-2">
          <FilePseudonymPanel resolveRoom={resolveFileRoom} open={showFilePanel} />
        </div>
      </ComposerPrimitive.Root>
      {fallback.detectedOrdinary && (
        <p role="status" className="text-meta px-2">
          {ui(ordinaryScheduleNotice)}
        </p>
      )}
      {queue.error && <p role="alert" className="text-meta text-status-danger px-2">{ui(queue.error)}</p>}
      {queue.receipt && (
        <details className="text-meta px-2">
          <summary>{ui("추가 입력을 받았습니다 · 가명 본문")}</summary>
          <p className="wrap-anywhere whitespace-pre-wrap">{queue.receipt}</p>
        </details>
      )}
      {(scope || runStatus) && (
        <div className="flex min-w-0 flex-wrap items-center gap-x-2 px-2">
          <p id="cli-composer-scope" className="text-meta text-muted-foreground min-w-0 wrap-anywhere empty:hidden">
            {scope}
          </p>
          {runStatus}
        </div>
      )}
    </div>
  );
}
