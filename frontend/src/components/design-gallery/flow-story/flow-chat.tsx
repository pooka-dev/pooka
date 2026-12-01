"use client";

import { CircleAlert, CircleCheck, LoaderCircle, TriangleAlert } from "lucide-react";
import type { MouseEvent } from "react";

import { Button } from "@/components/ui";
import type { FlowCopy } from "./messages";
import { flowCells, nextStage, type FlowAction, type FlowState, type WorkTab } from "./scenario";

export type OpenWork = (event: MouseEvent<HTMLElement>, tab: WorkTab, evidence?: boolean) => void;

const tone = {
  attached: "text-muted-foreground",
  notice: "ds-status-warning",
  drafting: "text-muted-foreground",
  review: "ds-status-warning",
  saving: "text-muted-foreground",
  approved: "ds-status-success",
  conflict: "ds-status-danger",
} as const;

const toolCount = { attached: 0, notice: 2 } as Partial<Record<FlowState["stage"], number>>;

export function stageTitle(state: FlowState, copy: FlowCopy) {
  const title = copy.stage[state.stage].title;
  return state.stage === "approved" ? `${title} · v${state.approved}` : title;
}

function StageIcon({ stage }: { stage: FlowState["stage"] }) {
  const className = "size-[1.1em] shrink-0";
  if (stage === "approved") return <CircleCheck aria-hidden className={className} />;
  if (stage === "conflict") return <TriangleAlert aria-hidden className={className} />;
  if (stage === "notice" || stage === "review") return <CircleAlert aria-hidden className={className} />;
  return <LoaderCircle aria-hidden className={`${className} motion-safe:animate-spin`} />;
}

/** One widget per run: later events of the same run update this card in place. */
function RunWidget({ state, copy, dispatch, onOpen }: FlowChatProps) {
  const stage = copy.stage[state.stage];
  const running = nextStage(state.stage) !== null;
  const status = state.stage === "attached" ? copy.app.preparing : running ? copy.app.streaming : copy.app.saved;
  const tools = toolCount[state.stage] ?? 3;
  const cell = flowCells[0];
  const showCell = !running;
  const detail = state.stage === "review" ? `${stage.detail} · ${copy.review.base(state.base)}` : stage.detail;
  const act = (event: MouseEvent<HTMLButtonElement>) => {
    if (state.stage === "notice") onOpen(event, "preview", true);
    else if (state.stage === "conflict") dispatch({ type: "latest" });
    else onOpen(event, "review");
  };

  return (
    <article className="flow-widget bg-card max-w-[34rem] space-y-1.5 rounded-lg border p-3" data-flow-widget="run">
      <p className="flow-meta flex flex-wrap items-center gap-x-1.5">
        <span>Codex · {status}</span>
        {tools > 0 && <span>· {copy.app.tools(tools)}</span>}
        <Button type="button" variant="link" className="flow-meta h-auto min-h-0 p-0" onClick={(event) => onOpen(event, "run")}>
          {copy.app.viewRun}
        </Button>
      </p>
      <h4 className={`flow-heading flex items-center gap-1.5 ${tone[state.stage]}`}>
        <StageIcon stage={state.stage} />
        {stageTitle(state, copy)}
      </h4>
      <p className="flow-meta">{detail}</p>
      {showCell && (
        <p className="flow-code tabular-nums">
          {cell.ref} · {cell.before} → {cell.after}
        </p>
      )}
      {stage.action && (
        <Button type="button" size="compact" variant={state.stage === "approved" ? "outline" : "secondary"} onClick={act}>
          {stage.action}
        </Button>
      )}
    </article>
  );
}

interface FlowChatProps {
  state: FlowState;
  copy: FlowCopy;
  dispatch: (action: FlowAction) => void;
  onOpen: OpenWork;
}

export function FlowChat(props: FlowChatProps) {
  const { state, copy } = props;
  const room = state.room;
  const runner = room === "doc" ? "Codex" : "Claude";
  const reply = state.replies[room];

  return (
    <div className="flow-chat space-y-4 px-4 py-4">
      {state.messages[room].map((message) =>
        message.role === "user" ? (
          <div key={message.id} className="ml-auto w-fit max-w-[85%] space-y-1 text-right">
            <p className="bg-secondary rounded-lg px-3 py-2 text-left whitespace-pre-wrap">
              {message.text ?? (message.key && copy.messages[message.key])}
            </p>
            {message.delivered && <p className="flow-meta">{copy.app.delivered}</p>}
          </div>
        ) : message.run ? (
          <RunWidget key={message.id} {...props} />
        ) : (
          <div key={message.id} className="space-y-1">
            <p className="flow-meta">{runner} · {copy.app.saved}</p>
            <p>{message.key && copy.messages[message.key]}</p>
          </div>
        ),
      )}
      {reply && (
        <p className="flow-meta flex items-center gap-1.5">
          <LoaderCircle aria-hidden className="size-[1.1em] motion-safe:animate-spin" />
          {runner} · {reply === "preparing" ? copy.app.preparing : copy.app.streaming}
        </p>
      )}
    </div>
  );
}
