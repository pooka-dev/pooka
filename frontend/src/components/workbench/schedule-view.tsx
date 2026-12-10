"use client";

import { useLayoutEffect, useRef, type ReactNode } from "react";
import { RoomListToggle } from "../chat/room-list-toggle";
import { WorkspaceBackButton } from "../chat/workspace-back-button";
import { useWorkspaceText } from "@/lib/workspace-copy";
import type { Conversation } from "@/types";
import type { AttentionItem } from "./attention";
import type { DocumentTarget } from "./document-dialog";
import { MonitorPanel } from "./monitor-panel";
import { hintClass, selectClass } from "./shared";
import styles from "../chat/conversation-layout.module.css";

export function ScheduleView({
  rooms, roomId, target, onRoomChange, onOpenDocument, controls, error, onBack, roomListAction,
}: {
  rooms: Conversation[];
  roomId: string;
  target?: AttentionItem;
  onRoomChange: (id: string) => void;
  onOpenDocument: (target: DocumentTarget) => void;
  controls?: ReactNode;
  error?: string;
  onBack?: () => void;
  roomListAction?: "open" | "expand";
}) {
  const ui = useWorkspaceText();
  const heading = useRef<HTMLHeadingElement>(null);
  useLayoutEffect(() => { heading.current?.focus({ preventScroll: true }); }, []);

  return (
    // eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions -- Escape returns to the conversation from this view.
    <section aria-label={ui("예약 작업")} className="flex min-h-0 min-w-0 flex-1 flex-col"
      onKeyDown={(event) => {
        const targetEl = event.target instanceof Element ? event.target : null;
        if (
          onBack &&
          event.key === "Escape" &&
          !event.defaultPrevented &&
          !event.nativeEvent.isComposing &&
          event.keyCode !== 229 &&
          !targetEl?.closest("dialog,[role='dialog'],[data-rmiz-modal-overlay],select") &&
          !document.querySelector("dialog[open]") &&
          event.currentTarget.contains(event.target as Node)
        ) {
          event.preventDefault();
          onBack();
        }
      }}
    >
      <header data-workspace-toolbar="schedule" data-native-primary-toolbar={!!roomListAction || undefined}
        className={`${styles.toolbar} flex shrink-0 items-center gap-2 px-3`}>
        {roomListAction && <RoomListToggle action={roomListAction} />}
        <WorkspaceBackButton onBack={onBack} />
        <h1 ref={heading} data-chat-room-heading data-schedule-heading tabIndex={-1} className="min-w-0 truncate text-heading">
          {ui("예약 작업")}
        </h1>
        <div className="ml-auto flex items-center gap-1">
          {controls}
        </div>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto w-full max-w-3xl space-y-5 px-3 py-5 sm:px-6">
          {error && <p role="alert" className="text-status-danger text-body">{ui(error)}</p>}
          {rooms.length > 0 ? (
            <label className="text-body grid max-w-xs gap-1.5">
              {ui("채팅방")}
              <select className={selectClass} value={roomId} onChange={(event) => onRoomChange(event.currentTarget.value)}>
                {roomId && !rooms.some(({ id }) => id === roomId) && (
                  <option value={roomId}>{target?.room_title || ui("채팅방")}</option>
                )}
                {rooms.map(({ id, title }) => <option key={id} value={id}>{title || ui("대화")}</option>)}
              </select>
            </label>
          ) : !roomId && <p className={hintClass}>{ui("예약을 연결할 채팅방을 먼저 만드세요.")}</p>}
          {roomId && <MonitorPanel
            key={roomId + (target?.run_id ?? "")}
            roomId={roomId}
            target={target}
            onOpenDocument={(runId) => onOpenDocument({ roomId, runId })}
            onUseSource={(id, filename) => onOpenDocument({ roomId, source: { id, filename } })}
          />}
        </div>
      </div>
    </section>
  );
}
