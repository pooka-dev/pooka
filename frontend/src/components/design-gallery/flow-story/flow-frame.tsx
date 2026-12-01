"use client";

import { useRef, type CSSProperties, type MouseEvent } from "react";
import { flushSync } from "react-dom";

import { Button } from "@/components/ui";
import { FlowChat, stageTitle, type OpenWork } from "./flow-chat";
import { FlowComposer } from "./flow-composer";
import { FlowFiles, FlowRooms } from "./flow-lists";
import { FlowWork } from "./flow-work";
import { flowGrid, flowPlacement, type FlowMode } from "./layout";
import type { FlowCopy } from "./messages";
import { isRunStage, type FlowAction, type FlowState, type RoomId } from "./scenario";
import { useEscape } from "./use-escape";

interface FlowFrameProps {
  state: FlowState;
  copy: FlowCopy;
  dispatch: (action: FlowAction) => void;
  mode: FlowMode;
  style: CSSProperties;
  label: string;
}

export function FlowFrame({ state, copy, dispatch, mode, style, label }: FlowFrameProps) {
  const opener = useRef<HTMLElement | null>(null);
  const roomsToggle = useRef<HTMLButtonElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const rooms = useRef<HTMLElement>(null);
  const header = useRef<HTMLElement>(null);
  const doc = state.room === "doc";
  const workOpen = doc && state.work.open;
  const place = flowPlacement(mode, state.front);
  const collapsed = mode === "stacked" && state.work.collapsed;
  const grid = flowGrid(mode, { work: workOpen, collapsed, files: doc });
  const docked = place.roomsDocked;
  const closeRooms = () => {
    dispatch({ type: "toggleRooms" });
    roomsToggle.current?.focus();
  };
  useEscape(rooms, closeRooms, !docked && state.roomsOpen);
  useEscape(header, closeRooms, !docked && state.roomsOpen);

  const onSwitch = (room: RoomId) => {
    flushSync(() => dispatch({ type: "switchRoom", room }));
    if (!docked) roomsToggle.current?.focus();
  };

  const onOpen: OpenWork = (event, tab, evidence) => {
    opener.current = event.currentTarget;
    dispatch({ type: "openWork", tab, evidence });
  };
  const onFile = (event: MouseEvent<HTMLElement>, file: "notice" | "tracker") => {
    opener.current = event.currentTarget;
    dispatch({ type: "file", file });
  };
  const onClose = () => {
    flushSync(() => dispatch({ type: "closeWork" }));
    const back = opener.current;
    const target = back?.isConnected && !back.closest("[hidden]") ? back : input.current;
    target?.focus();
  };
  const next = doc && ({
    notice: { label: copy.app.noticeCount, run: (event: MouseEvent<HTMLElement>) => onOpen(event, "preview", true) },
    review: { label: copy.app.reviewCount, run: (event: MouseEvent<HTMLElement>) => onOpen(event, "review") },
    conflict: { label: copy.stage.conflict.action, run: () => dispatch({ type: "latest" }) },
  } as Partial<Record<FlowState["stage"], { label?: string; run: (event: MouseEvent<HTMLElement>) => void }>>)[state.stage];

  return (
    <div data-flow-frame data-flow-mode={mode} role="group" aria-label={label} style={{ ...style, ...grid }}
      className="bg-background text-foreground ring-border grid overflow-hidden rounded-md ring-1">
      <header ref={header} style={{ gridArea: "head" }} className="bg-card flex min-w-0 flex-wrap items-center gap-2 border-b px-3 py-2">
        {!docked && (
          <Button ref={roomsToggle} type="button" size="compact" variant="ghost" aria-expanded={state.roomsOpen}
            aria-controls="flow-rooms" onClick={() => dispatch({ type: "toggleRooms" })}>
            {copy.app.rooms}
          </Button>
        )}
        <h3 className="flow-heading min-w-0 flex-1 wrap-anywhere">{doc ? copy.app.docRoom : copy.app.chatRoom}</h3>
        {doc && !next && <span className="flow-status text-muted-foreground">{stageTitle(state, copy)}</span>}
        {next && (
          <Button type="button" size="compact" variant="secondary" onClick={next.run}>
            {next.label}
          </Button>
        )}
        {doc && !place.filesDocked && (
          <Button type="button" size="compact" variant="ghost" onClick={(event) => onOpen(event, "files")}>
            {copy.app.files}
          </Button>
        )}
        {mode === "focus" && doc && (
          <div role="group" aria-label={copy.app.view} className="ds-segment">
            {(["chat", "work"] as const).map((value) => (
              <Button key={value} type="button" size="compact" variant="ghost" className="ds-segment-item"
                aria-pressed={state.front === value || (value === "chat" && !workOpen)}
                onClick={(event) => value === "chat" || workOpen ? dispatch({ type: "front", value })
                  : onOpen(event, state.work.detail)}>
                {copy.app[value]}
              </Button>
            ))}
          </div>
        )}
      </header>
      <nav ref={rooms} id="flow-rooms" aria-label={copy.app.rooms} hidden={!docked && !state.roomsOpen}
        style={{ gridArea: "rooms" }}
        className={docked ? "bg-card min-h-0 overflow-y-auto border-r" : "bg-card max-h-48 overflow-y-auto border-b"}>
        <FlowRooms state={state} copy={copy} onSwitch={onSwitch} />
      </nav>
      <section aria-label={copy.app.chat} hidden={workOpen && place.chatHidden}
        style={{ gridArea: "chat" }} className="min-h-0 min-w-0 overflow-y-auto">
        <FlowChat state={state} copy={copy} dispatch={dispatch} onOpen={onOpen} />
      </section>
      {workOpen && (
        <FlowWork state={state} copy={copy} dispatch={dispatch} onOpen={onOpen} onClose={onClose} onFile={onFile}
          filesDocked={place.filesDocked} collapsible={mode === "stacked"} collapsed={collapsed}
          hidden={place.workHidden}
          style={{ gridArea: place.work, borderInlineStart: docked ? "1px solid var(--color-border)" : undefined,
            borderBlockStart: docked ? undefined : "1px solid var(--color-border)" }} />
      )}
      {place.filesDocked && doc && (
        <aside aria-label={copy.app.files} style={{ gridArea: "files" }} className="bg-card min-h-0 overflow-y-auto border-l">
          <h4 className="flow-heading px-4 pt-3">{copy.app.files}</h4>
          <FlowFiles state={state} copy={copy} onSelect={onFile} />
        </aside>
      )}
      <div style={{ gridArea: "composer" }} hidden={workOpen && place.chatHidden} className="min-w-0">
        <FlowComposer state={state} copy={copy} dispatch={dispatch} onOpen={onOpen} input={input} />
      </div>
      <p role="status" className="sr-only">
        {doc && (isRunStage(state.stage) ? stageTitle(state, copy) : copy.stage.review.title)}
      </p>
    </div>
  );
}
