"use client";

import { FileSpreadsheet, FileText, ListChecks } from "lucide-react";
import type { MouseEvent } from "react";

import { stageTitle } from "./flow-chat";
import type { FlowCopy } from "./messages";
import type { FlowState, RoomId } from "./scenario";

const needsUser = (state: FlowState) => ["notice", "review", "conflict"].includes(state.stage);
const roomTone = (state: FlowState) =>
  state.stage === "conflict" ? "ds-status-danger" : needsUser(state) ? "ds-status-warning"
    : state.stage === "approved" ? "ds-status-success" : "text-muted-foreground";

interface ListProps {
  state: FlowState;
  copy: FlowCopy;
}

export function FlowRooms({ state, copy, onSwitch }: ListProps & { onSwitch: (room: RoomId) => void }) {
  const rooms: { id: RoomId; title: string; status: string; time: string; tone: string }[] = [
    { id: "doc", title: copy.app.docRoom, status: stageTitle(state, copy), time: copy.app.docTime, tone: roomTone(state) },
    { id: "chat", title: copy.app.chatRoom, status: `Claude · ${copy.app.saved}`, time: copy.app.chatTime,
      tone: "text-muted-foreground" },
  ];
  const attention = needsUser(state) ? 1 : 0;

  return (
    <div className="flow-rooms space-y-2 p-2">
      <p className="flex items-center gap-2 px-2 py-1 font-medium">
        <ListChecks aria-hidden className="size-[1.1em]" />
        {copy.app.attention}
        {attention > 0 && <span className="ds-status-chip ds-status-warning ml-auto">{attention}</span>}
      </p>
      <ul className="space-y-0.5">
        {rooms.map((room) => (
          <li key={room.id}>
            <button
              type="button"
              aria-current={state.room === room.id ? "page" : undefined}
              aria-labelledby={`flow-room-${room.id}-title`}
              aria-describedby={`flow-room-${room.id}`}
              className="hover:bg-accent aria-[current=page]:bg-accent grid w-full gap-0.5 rounded-md px-2 py-1.5 text-left"
              onClick={() => onSwitch(room.id)}
            >
              <span id={`flow-room-${room.id}-title`} className="font-medium wrap-anywhere">{room.title}</span>
              <span id={`flow-room-${room.id}`} className="flow-meta flex flex-wrap justify-between gap-x-2">
                <span className={room.tone}>{room.status}</span>
                <span>{room.time}</span>
              </span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function FlowFiles({ state, copy, onSelect }: ListProps & {
  onSelect: (event: MouseEvent<HTMLElement>, file: "notice" | "tracker") => void;
}) {
  const version = state.approved ?? state.base;
  const files = [
    { id: "notice" as const, name: copy.names.notice, kind: copy.fileKinds.hwpx, Icon: FileText },
    { id: "tracker" as const, name: copy.names.tracker, kind: copy.fileKinds.xlsx(version), Icon: FileSpreadsheet },
  ];
  return (
    <ul className="flow-files space-y-0.5 p-2">
      {files.map(({ id, name, kind, Icon }) => (
        <li key={id}>
          <button
            type="button"
            aria-pressed={state.file === id}
            className="hover:bg-accent aria-pressed:bg-accent grid w-full grid-cols-[auto_minmax(0,1fr)] items-start gap-x-2 rounded-md px-2 py-1.5 text-left"
            onClick={(event) => onSelect(event, id)}
          >
            <Icon aria-hidden className="row-span-2 mt-0.5 size-[1.1em]" />
            <span className="wrap-anywhere">{name}</span>
            <span className="flow-meta">{kind}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}
