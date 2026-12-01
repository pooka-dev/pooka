"use client";

import { FileText } from "lucide-react";
import { useId, useState, type RefObject } from "react";

import { Button } from "@/components/ui";
import type { OpenWork } from "./flow-chat";
import type { FlowCopy } from "./messages";
import { isRunning, type FlowAction, type FlowState } from "./scenario";

interface FlowComposerProps {
  state: FlowState;
  copy: FlowCopy;
  dispatch: (action: FlowAction) => void;
  onOpen: OpenWork;
  input: RefObject<HTMLTextAreaElement | null>;
}

function QueueWidget({ state, copy, dispatch }: Omit<FlowComposerProps, "onOpen" | "input">) {
  const room = state.room;
  const queue = state.queues[room];
  const [open, setOpen] = useState(true);
  const listId = useId();
  return (
    <div className="flow-widget rounded-md border px-2 py-1.5">
      <Button type="button" size="compact" variant="ghost" aria-expanded={open} aria-controls={listId}
        onClick={() => setOpen(!open)}>
        {copy.app.queued(queue.length)}
      </Button>
      <ul id={listId} hidden={!open} className="space-y-1 pt-1">
        {queue.map((item) => (
          <li key={item.id} className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1">
            <span className="min-w-0 truncate">{item.text}</span>
            <span className="flex items-center gap-2">
              <span className="flow-meta">{copy.app.waiting}</span>
              <Button type="button" size="compact" variant="outline"
                onClick={() => dispatch({ type: "sendNow", room, id: item.id })}>
                {copy.app.sendNow}
              </Button>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function FlowComposer({ state, copy, dispatch, onOpen, input }: FlowComposerProps) {
  const inputId = useId();
  const room = state.room;
  const runner = room === "doc" ? "Codex" : "Claude";
  const reply = state.replies[room];
  const running = isRunning(state, room);
  const activity = reply === "preparing" ? copy.app.preparing : running ? copy.app.streaming : copy.app.idle;
  const queued = state.queues[room].length;

  return (
    <div className="space-y-2 px-3 pt-2 pb-3">
      {room === "doc" && (
        <p className="flow-widget flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="sr-only">{copy.app.attachment}</span>
          <FileText aria-hidden className="size-[1.1em] shrink-0" />
          <Button type="button" variant="link" className="h-auto min-h-0 p-0 text-[length:inherit] wrap-anywhere"
            onClick={(event) => onOpen(event, "preview", true)}>
            {copy.names.notice}
          </Button>
          <span className="flow-meta">{state.stage === "attached" ? copy.app.reading : copy.app.read}</span>
        </p>
      )}
      {queued > 0 && <QueueWidget state={state} copy={copy} dispatch={dispatch} />}
      <form
        className="ds-control bg-card rounded-lg border"
        onSubmit={(event) => {
          event.preventDefault();
          dispatch({ type: "send", room });
        }}
      >
        <label htmlFor={inputId} className="sr-only">{copy.app.composer}</label>
        <textarea
          ref={input}
          id={inputId}
          rows={2}
          value={state.drafts[room]}
          placeholder={copy.app.placeholder}
          className="flow-composer placeholder:text-muted-foreground block w-full resize-none bg-transparent px-3 py-2"
          onChange={(event) => dispatch({ type: "draft", room, text: event.target.value })}
          onKeyDown={(event) => {
            if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
            event.preventDefault();
            event.currentTarget.form?.requestSubmit();
          }}
        />
        <div className="flex flex-wrap items-center justify-between gap-2 px-2 pb-2">
          <p className="flow-status text-muted-foreground">
            {runner} · {activity}
            {queued > 0 && ` · ${copy.app.queued(queued)}`}
          </p>
          <Button type="submit" size="compact">{copy.app.send}</Button>
        </div>
      </form>
    </div>
  );
}
