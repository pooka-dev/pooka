export type Stage = "attached" | "notice" | "drafting" | "review" | "saving" | "approved" | "conflict";
export type RoomId = "doc" | "chat";
export type WorkTab = "review" | "preview" | "run" | "files";
type MessageKey = "docAsk" | "chatAsk" | "chatAnswer" | "docReply" | "chatReply";
type ReplyPhase = "preparing" | "streaming";

export interface FlowMessage {
  id: string;
  role: "user" | "assistant";
  text?: string;
  key?: MessageKey;
  run?: true;
  delivered?: true;
}

export type LogEntry =
  | { type: "openReview" | "approve"; requests: number; cells: number; base: number }
  | { type: "approved" | "latest"; version: number }
  | { type: "conflict" | "queued" | "delivered" }
  | { type: "flushed"; count: number };

export const flowCells = [
  { ref: "Sheet1!B4", item: "A-102", field: "due", before: "12/15", after: "12/18" },
  { ref: "Sheet1!B7", item: "B-210", field: "due", before: "12/20", after: "12/22" },
  { ref: "Sheet1!E4", item: "A-102", field: "note", before: "—", after: null },
] as const;

const runStages: Stage[] = ["attached", "notice", "drafting", "review"];
export const isRunStage = (stage: Stage) => runStages.includes(stage);

export const initialFlow = {
  room: "doc" as RoomId,
  stage: "attached" as Stage,
  drafts: { doc: "", chat: "" } as Record<RoomId, string>,
  messages: {
    doc: [{ id: "doc-1", role: "user", key: "docAsk" }, { id: "doc-2", role: "assistant", run: true }],
    chat: [{ id: "chat-1", role: "user", key: "chatAsk" }, { id: "chat-2", role: "assistant", key: "chatAnswer" }],
  } as Record<RoomId, FlowMessage[]>,
  queues: { doc: [], chat: [] } as Record<RoomId, { id: string; text: string }[]>,
  replies: { doc: null, chat: null } as Record<RoomId, ReplyPhase | null>,
  /** Input the runner already accepted; it is answered when the current run ends. */
  owed: { doc: false, chat: false } as Record<RoomId, boolean>,
  work: { open: false, collapsed: false, tab: "review" as WorkTab, detail: "review" as Exclude<WorkTab, "files"> },
  focus: { request: 0, target: "review" as WorkTab | "evidence" },
  selected: flowCells.map((cell) => cell.ref) as string[],
  current: flowCells[0].ref as string,
  base: 3,
  approved: null as number | null,
  conflict: false,
  conflictOnSave: false,
  requests: 0,
  log: [] as LogEntry[],
  front: "chat" as "chat" | "work",
  roomsOpen: false,
  file: null as "notice" | "tracker" | null,
  sequence: 0,
};

export type FlowState = typeof initialFlow;

export type FlowAction =
  | { type: "advance" | "approve" | "settle" | "latest" | "closeWork" | "collapse" | "toggleRooms" }
  | { type: "draft"; room: RoomId; text: string }
  | { type: "send" | "switchRoom" | "replyNext"; room: RoomId }
  | { type: "sendNow"; room: RoomId; id: string }
  | { type: "openWork"; tab: WorkTab; evidence?: boolean; focus?: boolean }
  | { type: "toggleCell" | "currentCell"; ref: string }
  | { type: "conflict"; value: boolean }
  | { type: "front"; value: "chat" | "work" }
  | { type: "file"; file: "notice" | "tracker" };

export const nextStage = (stage: Stage) => {
  const index = runStages.indexOf(stage);
  return index >= 0 && index < runStages.length - 1 ? runStages[index + 1] : null;
};

export const isRunning = (state: FlowState, room: RoomId) =>
  state.replies[room] !== null || (room === "doc" && nextStage(state.stage) !== null);

/** When a room's run ends, send what waited in this window and answer what the runner accepted. */
function release(state: FlowState, room: RoomId): FlowState {
  const queued = state.queues[room];
  if (isRunning(state, room) || (queued.length === 0 && !state.owed[room])) return state;
  const sent = queued.map((item): FlowMessage => ({ id: item.id, role: "user", text: item.text }));
  return {
    ...state,
    queues: { ...state.queues, [room]: [] },
    owed: { ...state.owed, [room]: false },
    replies: { ...state.replies, [room]: "preparing" },
    messages: { ...state.messages, [room]: [...state.messages[room], ...sent] },
    log: sent.length > 0 ? [...state.log, { type: "flushed", count: sent.length }] : state.log,
  };
}

function openWork(state: FlowState, tab: WorkTab, evidence = false, focus = true): FlowState {
  const opensReview = tab === "review" && (!state.work.open || state.work.tab !== "review");
  return {
    ...state,
    work: { open: true, collapsed: false, tab, detail: tab === "files" ? state.work.detail : tab },
    focus: focus ? { request: state.focus.request + 1, target: evidence ? "evidence" : tab } : state.focus,
    front: "work",
    log: opensReview && state.stage === "review"
      ? [...state.log, { type: "openReview", requests: state.requests, cells: state.selected.length, base: state.base }]
      : state.log,
  };
}

export function flowReducer(state: FlowState, action: FlowAction): FlowState {
  const id = `m-${state.sequence + 1}`;
  const next = { ...state, sequence: state.sequence + 1 };
  switch (action.type) {
    case "advance": {
      const stage = nextStage(state.stage);
      return stage ? release({ ...state, stage }, "doc") : state;
    }
    case "draft":
      return { ...state, drafts: { ...state.drafts, [action.room]: action.text } };
    case "send": {
      const { room } = action;
      const text = state.drafts[room].trim();
      if (!text) return state;
      const drafts = { ...state.drafts, [room]: "" };
      if (isRunning(state, room)) {
        return { ...next, drafts, queues: { ...state.queues, [room]: [...state.queues[room], { id, text }] },
          log: [...state.log, { type: "queued" }] };
      }
      return { ...next, drafts, replies: { ...state.replies, [room]: "preparing" },
        messages: { ...state.messages, [room]: [...state.messages[room], { id, role: "user", text }] } };
    }
    case "replyNext": {
      const { room } = action;
      const phase = state.replies[room];
      if (!phase) return state;
      if (phase === "preparing") return { ...state, replies: { ...state.replies, [room]: "streaming" } };
      const answer: FlowMessage = { id, role: "assistant", key: room === "doc" ? "docReply" : "chatReply" };
      return release({ ...next, replies: { ...state.replies, [room]: null },
        messages: { ...state.messages, [room]: [...state.messages[room], answer] } }, room);
    }
    case "sendNow": {
      const item = state.queues[action.room].find((queued) => queued.id === action.id);
      if (!item) return state;
      const message: FlowMessage = { id: item.id, role: "user", text: item.text, delivered: true };
      return { ...state,
        queues: { ...state.queues, [action.room]: state.queues[action.room].filter((queued) => queued !== item) },
        messages: { ...state.messages, [action.room]: [...state.messages[action.room], message] },
        owed: { ...state.owed, [action.room]: true },
        log: [...state.log, { type: "delivered" }] };
    }
    case "switchRoom":
      return { ...state, room: action.room, roomsOpen: false, front: "chat" };
    case "openWork":
      return openWork(state, action.tab, action.evidence, action.focus);
    case "closeWork":
      return { ...state, work: { ...state.work, open: false }, front: "chat" };
    case "collapse":
      return { ...state, work: { ...state.work, collapsed: !state.work.collapsed } };
    case "toggleCell": {
      const selected = state.selected.includes(action.ref)
        ? state.selected.filter((ref) => ref !== action.ref)
        : flowCells.map((cell) => cell.ref).filter((ref) => ref === action.ref || state.selected.includes(ref));
      return { ...state, selected, current: action.ref };
    }
    case "currentCell":
      return { ...state, current: action.ref };
    case "approve":
      if (state.stage !== "review" || state.selected.length === 0) return state;
      return { ...state, stage: "saving", requests: state.requests + 1, conflictOnSave: state.conflict,
        log: [...state.log, { type: "approve", requests: state.requests + 1, cells: state.selected.length, base: state.base }] };
    case "settle":
      if (state.stage !== "saving") return state;
      return state.conflictOnSave
        ? { ...state, stage: "conflict", log: [...state.log, { type: "conflict" }] }
        : { ...state, stage: "approved", approved: state.base + 1,
          log: [...state.log, { type: "approved", version: state.base + 1 }] };
    case "latest":
      if (state.stage !== "conflict") return state;
      return openWork({ ...state, stage: "review", base: state.base + 1, conflict: false,
        log: [...state.log, { type: "latest", version: state.base + 1 }] }, "review");
    case "conflict":
      return { ...state, conflict: action.value };
    case "front":
      return { ...state, front: action.value };
    case "toggleRooms":
      return { ...state, roomsOpen: !state.roomsOpen };
    case "file":
      return openWork({ ...state, file: action.file }, action.file === "notice" ? "preview" : "review");
  }
}
