"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject } from "react";
import { createPortal } from "react-dom";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { Button } from "@/components/ui/button";
import { DialogOverlay } from "@/components/ui/dialog";
import {
  ACTIVE_PHASES,
  PHASE_LABEL,
  disconnected,
  followCliRun,
  initialSession,
  reduceSession,
  type FeedItem,
  type SessionRow,
  type SessionState,
} from "@/lib/cli-session";
import { cn } from "@/lib/utils";
import { useSessionDock } from "./session-dock";

export interface SessionTarget {
  room: string;
  run: string;
  /** Visible runner name of this response, e.g. "Claude Code" or "Codex". */
  engine: string;
}

/** Subscribe to one attempt while `enabled`. Closing clears the view; reconnect keeps it. */
export function useSessionFeed(target: SessionTarget | null, enabled: boolean) {
  const engine = target?.engine ?? "";
  const [state, setState] = useState<SessionState>(() => initialSession(engine));
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const current = useRef(state);
  const apply = useCallback((next: SessionState) => {
    current.current = next;
    setState(next);
  }, []);
  const room = target?.room;
  const run = target?.run;

  useEffect(() => {
    if (!enabled) apply(initialSession(engine));
  }, [enabled, run, engine, apply]);

  useEffect(() => {
    if (!enabled || !room || !run) return;
    const controller = new AbortController();
    setError(null);
    if (current.current.observer !== "ended") apply({ ...current.current, observer: "connecting" });
    followCliRun(room, run, current.current.last, controller.signal, (item: FeedItem) =>
      apply(reduceSession(current.current, item)),
    )
      .then((ended) => {
        if (!ended && !controller.signal.aborted) apply(disconnected(current.current));
      })
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        setError(reason instanceof Error ? reason.message : "출력 연결을 열지 못했습니다.");
        apply(disconnected(current.current));
      });
    return () => controller.abort();
  }, [enabled, room, run, attempt, apply]);

  return { state, error, reconnect: () => setAttempt((value) => value + 1) };
}

/** What the panel remembers across a dock ↔ dialog switch. */
export interface PanelMemory {
  top: number;
  follow: boolean;
  focus: string | null;
}

interface PanelProps {
  target: SessionTarget;
  roomTitle: string;
  state: SessionState;
  error: string | null;
  chatActive: boolean;
  onReconnect: () => void;
  onClose: () => void;
  memory: RefObject<PanelMemory>;
}

/** Wide rooms dock the panel beside the chat; narrow ones open the same panel as a modal. */
export function CliSessionView(props: PanelProps) {
  const ui = useWorkspaceText();
  const dock = useSessionDock();
  const docked = dock.wide && !!dock.node;
  if (docked && dock.node) {
    return createPortal(
      <aside
        className="bg-background flex min-h-0 w-[clamp(360px,35vw,450px)] shrink-0 flex-col border-l"
        style={{ maxWidth: dock.availableWidth }}
        aria-label={ui("CLI 세션 출력")}
      >
        <SessionPanel {...props} mode="dock" />
      </aside>,
      dock.node,
    );
  }
  return (
    <DialogPrimitive.Root open onOpenChange={(open) => !open && props.onClose()}>
      <DialogPrimitive.Portal>
        <DialogOverlay />
        <DialogPrimitive.Content
          aria-describedby={undefined}
          className="bg-background shadow-dialog rounded-dialog fixed inset-0 z-50 m-auto flex h-[min(82dvh,700px)] w-[min(calc(100%-2rem),37rem)] flex-col overflow-hidden border"
          onOpenAutoFocus={(event) => event.preventDefault()}
          onCloseAutoFocus={(event) => event.preventDefault()}
          onEscapeKeyDown={(event) => {
            if (event.isComposing) event.preventDefault();
          }}
        >
          <SessionPanel {...props} mode="dialog" />
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}

const getClock = (locale: string) => new Intl.DateTimeFormat(locale, {
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hour12: false,
});

function SessionPanel({
  target,
  roomTitle,
  state,
  error,
  chatActive,
  onReconnect,
  onClose,
  memory,
  mode,
}: PanelProps & { mode: "dock" | "dialog" }) {
  const ui = useWorkspaceText();
  const clock = useMemo(() => getClock(ui.locale), [ui.locale]);
  const scroller = useRef<HTMLDivElement>(null);
  const root = useRef<HTMLElement>(null);
  const [follow, setFollow] = useState(memory.current.follow);
  const active = ACTIVE_PHASES.has(state.phase);
  const lost = state.observer === "disconnected";
  const hasCli = state.rows.some((row) => row.kind === "event" && row.source === "cli");
  const waiting = !hasCli && active && state.phase !== "stopping" && !lost;
  const canReconnect = lost && (chatActive || active);
  const titleId = "cli-session-title";

  // Restore the reading position and the focused control after mounting (also after resizing).
  useLayoutEffect(() => {
    const box = scroller.current;
    if (box) box.scrollTop = memory.current.follow ? box.scrollHeight : memory.current.top;
    const key = memory.current.focus ?? "close";
    const target = root.current?.querySelector<HTMLElement>(`[data-focus="${key}"]`);
    (target ?? root.current?.querySelector<HTMLElement>('[data-focus="close"]'))?.focus({
      preventScroll: true,
    });
    // Mount-only: later focus is the user's.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useLayoutEffect(() => {
    const box = scroller.current;
    if (box && follow) box.scrollTop = box.scrollHeight;
  }, [state.rows, follow]);

  // Remember the focused control across a dock/dialog switch; in the dock, Escape closes the
  // panel only while focus is inside it and no IME composition or open menu takes the key.
  useEffect(() => {
    const section = root.current;
    if (!section) return;
    const focus = (event: FocusEvent) => {
      memory.current.focus = (event.target as HTMLElement).dataset.focus ?? null;
    };
    const key = (event: KeyboardEvent) => {
      if (mode !== "dock" || event.key !== "Escape" || event.isComposing) return;
      if (event.defaultPrevented) return;
      event.stopPropagation();
      onClose();
    };
    section.addEventListener("focusin", focus);
    section.addEventListener("keydown", key);
    return () => {
      section.removeEventListener("focusin", focus);
      section.removeEventListener("keydown", key);
    };
  }, [memory, mode, onClose]);

  const onScroll = () => {
    const box = scroller.current;
    if (!box) return;
    const atEnd = box.scrollHeight - box.scrollTop - box.clientHeight <= 24;
    memory.current.top = box.scrollTop;
    memory.current.follow = atEnd;
    setFollow(atEnd);
  };
  const toLatest = () => {
    const box = scroller.current;
    memory.current.follow = true;
    setFollow(true);
    if (box) box.scrollTop = box.scrollHeight;
  };

  const notice = lost
    ? chatActive || active
      ? ui("출력 연결이 끊겼습니다. 채팅에서는 계속 실행 중입니다.")
      : ui("출력 연결이 종료되었습니다.")
    : state.observer === "revoked"
      ? ui("이 방의 출력에 더 이상 접근할 수 없습니다.")
      : state.phase === "save_failed"
        ? ui("CLI에서 응답을 받았습니다. 채팅 답변을 저장하지 못했습니다.")
        : waiting
          ? state.phase === "connecting"
            ? ui("실행기를 확인하고 있습니다.")
            : ui("첫 출력을 기다리는 중입니다.")
          : null;
  const footer = lost
    ? ui("마지막으로 받은 출력")
    : active
      ? ui("이 실행의 출력")
      : ui("이 실행의 출력이 종료되었습니다.");
  const status = lost ? ui("출력 연결이 끊겼습니다 · 마지막 확인한 출력") : ui(PHASE_LABEL[state.phase]);

  return (
    <section
      ref={root}
      id="cli-session-panel"
      aria-labelledby={mode === "dock" ? titleId : undefined}
      className="flex min-h-0 flex-1 flex-col"
    >
      <header className="grid gap-1 border-b px-4 pt-4 pb-3">
        <div className="flex items-start justify-between gap-2">
          {mode === "dialog" ? (
            <DialogPrimitive.Title className="text-heading wrap-anywhere">
              {ui("{0} 터미널 출력", [target.engine])}
            </DialogPrimitive.Title>
          ) : (
            <h2 id={titleId} className="text-heading wrap-anywhere">
              {ui("{0} 터미널 출력", [target.engine])}
            </h2>
          )}
          <Button
            type="button"
            variant="ghost"
            size="compact"
            data-focus="close"
            aria-label={ui("터미널 출력 닫기")}
            onClick={onClose}
          >{ui("닫기")}
          </Button>
        </div>
        <p className="text-meta text-muted-foreground wrap-anywhere">{ui("{0} · 읽기 전용", [roomTitle])}</p>
        <p className="text-body font-medium wrap-anywhere">{status}</p>
        <p className="sr-only" role="status" aria-atomic="true">
          {status}
        </p>
      </header>
      <div className="text-meta text-muted-foreground grid gap-0.5 px-4 pt-3 pb-2">
        <p>{ui("CLI에서 수신한 출력 중 표시 가능한 내용입니다.")}</p>
        {state.recentOnly && <p>{ui("최근 출력부터 표시")}</p>}
        {state.missed && <p>{ui("중간 출력 일부를 받지 못했습니다.")}</p>}
      </div>
      {(notice || error) && (
        <div className="bg-muted text-body mx-4 mb-2 grid justify-items-start gap-2 rounded-md border px-3 py-2">
          {notice && <p>{notice}</p>}
          {error && <p className="text-status-danger">{ui(error)}</p>}
          {canReconnect && (
            <Button type="button" variant="outline" data-focus="reconnect" onClick={onReconnect}>{ui("이 실행의 출력 다시 연결")}
            </Button>
          )}
        </div>
      )}
      {/* The output is a scrollable region; keyboard users reach it to scroll. */}
      <div
        ref={scroller}
        // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- scrollable output
        tabIndex={0}
        role="region"
        aria-label={ui("출력 내용")}
        data-focus="output"
        onScroll={onScroll}
        className="bg-card min-h-10 flex-1 [scrollbar-gutter:stable] overflow-auto border-y px-4 [overflow-anchor:none]"
      >
        <ol className="divide-y">
          {state.rows.map((row) => (
            <OutputRow key={row.kind === "event" ? row.seq : `gap-${row.from}`} row={row} clock={clock} />
          ))}
        </ol>
      </div>
      <footer className="flex min-h-12 flex-wrap items-center justify-between gap-2 px-4 py-2">
        <div className="text-meta text-muted-foreground">
          <p>{footer}</p>
          {mode === "dialog" && active && state.phase !== "stopping" && (
            <p>{ui("중지하려면 닫고 채팅에서 ‘실행 중지’를 누르세요.")}</p>
          )}
        </div>
        {!follow && (
          <Button
            type="button"
            variant="outline"
            size="compact"
            data-focus="latest"
            onClick={toLatest}
          >{ui("최신 출력으로")}
          </Button>
        )}
      </footer>
    </section>
  );
}

function OutputRow({ row, clock }: { row: SessionRow; clock: Intl.DateTimeFormat }) {
  const ui = useWorkspaceText();
  if (row.kind === "gap") {
    return (
      <li className="text-meta text-muted-foreground py-2">
        {row.initial
          ? ui("이전 출력 일부 생략")
          : ui("받지 못한 출력 {0}개를 건너뛰었습니다.", [row.to - row.from + 1])}
      </li>
    );
  }
  const at = new Date(row.at);
  let text = row.text;
  if (row.source === "pooka") {
    const failure = row.failure;
    text = failure
      ? ui("실행 실패 · {0} {1}", [
          ui(failure.reason),
          failure.possibly_sent
            ? ui("입력이 CLI에 전달됐을 수 있습니다.")
            : ui("CLI에 입력을 보내기 전에 중단했습니다."),
        ])
      : ui(text);
  }
  return (
    <li data-source={row.source} className="grid grid-cols-[7ch_minmax(0,1fr)] gap-2.5 py-2.5">
      <time
        dateTime={row.at}
        className="text-meta text-muted-foreground font-mono leading-5 tabular-nums"
      >
        {Number.isNaN(at.getTime()) ? "" : clock.format(at)}
      </time>
      <span className="min-w-0">
        <span className="text-meta text-muted-foreground block">
          {row.source === "cli" ? ui("CLI 출력") : ui("POOKA 상태")}
        </span>
        <span
          className={cn(
            "text-body block wrap-anywhere whitespace-pre-wrap",
            row.source === "cli" && "font-mono",
          )}
        >
          {text}
        </span>
      </span>
    </li>
  );
}
