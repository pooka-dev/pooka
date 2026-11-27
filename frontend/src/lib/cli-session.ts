/**
 * Read-only session view of one app-started CLI attempt.
 *
 * The backend numbers each display event. The viewer keeps the last sequence it rendered and
 * reconnects with `after`, so a dropped connection is reported as a gap instead of repeating or
 * silently skipping lines. Nothing here can start, stop or save a run.
 */

export type CliPhase =
  "connecting" | "running" | "saving" | "saved" | "save_failed" | "failed" | "stopping" | "stopped";

export const ACTIVE_PHASES: ReadonlySet<CliPhase> = new Set(["connecting", "running", "stopping"]);
export const CLOSED_PHASES: ReadonlySet<CliPhase> = new Set([
  "saved",
  "save_failed",
  "failed",
  "stopped",
]);

/** Visible state names. They match the chat response status so both read the same way. */
export const PHASE_LABEL: Record<CliPhase, string> = {
  connecting: "실행기 연결 확인 중",
  running: "실행 중",
  saving: "CLI 응답 완료 · 답변 저장 중",
  saved: "답변 저장 완료",
  save_failed: "CLI 응답 완료 · 답변을 저장하지 못했습니다",
  failed: "실행 실패",
  stopping: "중지 요청 중",
  stopped: "중단됨",
};

type SessionFailure = { reason: string; possibly_sent: boolean };

export type SessionRow =
  | { kind: "event"; seq: number; at: string; source: "pooka" | "cli"; text: string; failure?: SessionFailure }
  | { kind: "gap"; from: number; to: number; initial: boolean };

/** `revoked`: the room or access is gone. `ended`: the run closed and every event arrived. */
export type Observer = "connecting" | "live" | "disconnected" | "ended" | "revoked";

export interface SessionState {
  engine: string;
  phase: CliPhase;
  rows: SessionRow[];
  last: number;
  observer: Observer;
  /** The first open began after older output had left the bounded buffer. */
  recentOnly: boolean;
  /** A reconnect could not recover part of the output. */
  missed: boolean;
}

export const MAX_ROWS = 400;

export function initialSession(engine: string): SessionState {
  return {
    engine,
    phase: "connecting",
    rows: [],
    last: 0,
    observer: "connecting",
    recentOnly: false,
    missed: false,
  };
}

export type FeedItem =
  | { type: "hello"; engine: string; phase: CliPhase; first: number; last: number }
  | { type: "gap"; from: number; to: number }
  | {
      type: "event";
      seq: number;
      at: string;
      source: "pooka" | "cli";
      text: string;
      phase: CliPhase;
      failure?: SessionFailure;
    }
  | { type: "end"; phase: CliPhase; reason?: string }
  | { type: "ping" };

const PHASES = new Set<string>(Object.keys(PHASE_LABEL));
const isPhase = (value: unknown): value is CliPhase =>
  typeof value === "string" && PHASES.has(value);
const isSeq = (value: unknown): value is number =>
  typeof value === "number" && Number.isSafeInteger(value) && value >= 0;

function parseFailure(value: unknown): SessionFailure | undefined {
  if (!value || typeof value !== "object") return undefined;
  const { reason, possibly_sent } = value as Partial<SessionFailure>;
  if (typeof reason === "string" && typeof possibly_sent === "boolean") {
    return { reason: reason.slice(0, 4000), possibly_sent };
  }
}

/** Accept only the documented frame shapes; anything else is dropped. */
export function parseFeedItem(line: string): FeedItem | null {
  let item: Record<string, unknown>;
  try {
    const parsed: unknown = JSON.parse(line);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return null;
    item = parsed as Record<string, unknown>;
  } catch {
    return null;
  }
  switch (item.type) {
    case "hello":
      return typeof item.engine === "string" &&
        isPhase(item.phase) &&
        isSeq(item.first) &&
        isSeq(item.last)
        ? {
            type: "hello",
            engine: item.engine,
            phase: item.phase,
            first: item.first,
            last: item.last,
          }
        : null;
    case "gap":
      return isSeq(item.from) && isSeq(item.to) && item.from <= item.to
        ? { type: "gap", from: item.from, to: item.to }
        : null;
    case "event":
      return isSeq(item.seq) &&
        typeof item.at === "string" &&
        (item.source === "pooka" || item.source === "cli") &&
        typeof item.text === "string" &&
        isPhase(item.phase)
        ? {
            type: "event",
            seq: item.seq,
            at: item.at,
            source: item.source,
            text: item.text.slice(0, 4000),
            phase: item.phase,
            ...(item.source === "pooka" && item.phase === "failed" && {
              failure: parseFailure(item.failure),
            }),
          }
        : null;
    case "end":
      return isPhase(item.phase)
        ? {
            type: "end",
            phase: item.phase,
            reason: typeof item.reason === "string" ? item.reason : undefined,
          }
        : null;
    case "ping":
      return { type: "ping" };
    default:
      return null;
  }
}

function trim(rows: SessionRow[]) {
  return rows.length > MAX_ROWS ? rows.slice(rows.length - MAX_ROWS) : rows;
}

/** Fold one feed frame into the view. Events at or before `last` are duplicates and ignored. */
export function reduceSession(state: SessionState, item: FeedItem): SessionState {
  switch (item.type) {
    case "hello":
      return { ...state, engine: item.engine, phase: item.phase, observer: "live" };
    case "gap": {
      if (item.to <= state.last) return state;
      const initial = state.last === 0 && state.rows.length === 0;
      return {
        ...state,
        rows: trim([...state.rows, { kind: "gap", from: item.from, to: item.to, initial }]),
        last: item.to,
        recentOnly: state.recentOnly || initial,
        missed: state.missed || !initial,
      };
    }
    case "event":
      if (item.seq <= state.last) return state;
      return {
        ...state,
        phase: item.phase,
        last: item.seq,
        rows: trim([
          ...state.rows,
          {
            kind: "event",
            seq: item.seq,
            at: item.at,
            source: item.source,
            text: item.text,
            ...(item.failure && { failure: item.failure }),
          },
        ]),
      };
    case "end":
      // `expired`: the server closed a long viewer; the run may continue, so offer to reconnect.
      if (item.reason === "expired") return disconnected(state);
      return {
        ...state,
        phase: item.reason === "revoked" ? state.phase : item.phase,
        observer: item.reason === "revoked" ? "revoked" : "ended",
      };
    default:
      return state;
  }
}

export function disconnected(state: SessionState): SessionState {
  return state.observer === "ended" || state.observer === "revoked"
    ? state
    : { ...state, observer: "disconnected" };
}

export function sessionEventsUrl(room: string, run: string, after: number) {
  return (
    "/api/workbench/runtime/rooms/" +
    encodeURIComponent(room) +
    "/cli-runs/" +
    encodeURIComponent(run) +
    "/events?after=" +
    String(Math.max(0, Math.floor(after)))
  );
}

/**
 * Read one subscription until the server ends it. Resolves `true` after an `end` frame and
 * `false` when the connection closed without one. Abort with `signal` to close the viewer.
 */
export async function followCliRun(
  room: string,
  run: string,
  after: number,
  signal: AbortSignal,
  onItem: (item: FeedItem) => void,
): Promise<boolean> {
  const response = await fetch(sessionEventsUrl(room, run, after), {
    cache: "no-store",
    signal,
  });
  if (!response.ok || !response.body) {
    const detail = await response.json().catch(() => null);
    throw new Error(
      typeof detail?.detail === "string" ? detail.detail : "출력 연결을 열지 못했습니다.",
    );
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let pending = "";
  let ended = false;
  const consume = (line: string) => {
    if (!line.trim()) return;
    const item = parseFeedItem(line);
    if (!item) return;
    if (item.type === "end") ended = true;
    onItem(item);
  };
  try {
    while (!ended) {
      const part = await reader.read();
      if (part.done) {
        consume(pending + decoder.decode());
        break;
      }
      pending += decoder.decode(part.value, { stream: true });
      let index;
      while ((index = pending.indexOf("\n")) >= 0) {
        consume(pending.slice(0, index));
        pending = pending.slice(index + 1);
      }
      if (pending.length > 256 * 1024) throw new Error("출력 프레임이 한도를 초과했습니다.");
    }
  } finally {
    await reader.cancel().catch(() => undefined);
  }
  return ended;
}

/** Closed phase of an attempt after the chat stream stopped, or null if not confirmed in time. */
export async function settledPhase(
  room: string,
  run: string,
  timeoutMs = 5000,
): Promise<CliPhase | null> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  let phase: CliPhase | null = null;
  try {
    // Ask only for what comes after the newest event: the hello and the end frame.
    await followCliRun(room, run, 2 ** 31, controller.signal, (item) => {
      if (item.type === "end" && !item.reason && CLOSED_PHASES.has(item.phase)) phase = item.phase;
    });
  } catch {
    return phase;
  } finally {
    clearTimeout(timer);
  }
  return phase;
}
