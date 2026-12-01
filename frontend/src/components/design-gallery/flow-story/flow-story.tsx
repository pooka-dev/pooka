"use client";

import { useEffect, useId, useReducer, useRef, useState, type CSSProperties, type RefObject } from "react";

import { Button, Label, Switch } from "@/components/ui";
import { FlowFrame } from "./flow-frame";
import { flowMode, flowViewport } from "./layout";
import { flowMessages, type FlowCopy, type FlowLocale } from "./messages";
import { flowReducer, initialFlow, nextStage, type FlowAction, type FlowState, type LogEntry, type RoomId } from "./scenario";

const frames = [
  { width: 1440, height: 900 },
  { width: 1024, height: 768 },
  { width: 720, height: 520 },
] as const;
const scales = [100, 125, 200] as const;

type SizeKey = keyof FlowCopy["sizes"];
const proposed: Record<SizeKey, number> = {
  chat: 12, composer: 11, rooms: 12, files: 12, panel: 12, widget: 12, status: 12, code: 12,
};
const current = { ...proposed, chat: 13, composer: 12 };
const ranges: Record<SizeKey, [number, number]> = {
  chat: [10, 32], composer: [10, 28], rooms: [11, 20], files: [11, 20],
  panel: [11, 24], widget: [11, 24], status: [11, 22], code: [11, 24],
};

function useAvailableWidth(target: RefObject<HTMLElement | null>) {
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const element = target.current;
    if (!element || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => setWidth(element.clientWidth));
    observer.observe(element);
    return () => observer.disconnect();
  }, [target]);
  return width;
}

function useReplyTimer(room: RoomId, phase: FlowState["replies"][RoomId], dispatch: (action: FlowAction) => void) {
  useEffect(() => {
    if (!phase) return;
    const timer = window.setTimeout(() => dispatch({ type: "replyNext", room }), phase === "preparing" ? 500 : 700);
    return () => window.clearTimeout(timer);
  }, [room, phase, dispatch]);
}

/** Keeps the typed text while it is outside the range, so "1" can become "12". */
function SizeInput({ label, value, range, onChange }: {
  label: string; value: number; range: [number, number]; onChange: (value: number) => void;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const [min, max] = range;
  return (
    <Label className="grid gap-1">
      <span className="ds-meta">{label}</span>
      <input type="number" min={min} max={max} value={draft ?? value}
        className="ds-control bg-card min-h-8 rounded-md border px-2"
        onChange={(event) => {
          const next = Number(event.target.value);
          setDraft(event.target.value);
          if (event.target.value !== "" && next >= min && next <= max) onChange(next);
        }}
        onBlur={() => setDraft(null)} />
    </Label>
  );
}

function describe(entry: LogEntry, copy: FlowCopy) {
  switch (entry.type) {
    case "openReview": return copy.log.openReview(entry.requests);
    case "approve": return copy.log.approve(entry.cells, entry.base);
    case "approved": return copy.log.approved(entry.version);
    case "latest": return copy.log.latest(entry.version);
    case "flushed": return copy.log.flushed(entry.count);
    default: return copy.log[entry.type];
  }
}

function Segment<T extends string | number>({ legend, options, value, onChange, label }: {
  legend: string; options: readonly T[]; value: T | null; onChange: (value: T) => void; label: (value: T) => string;
}) {
  return (
    <fieldset className="flex min-w-0 flex-wrap items-center gap-2">
      <legend className="ds-meta float-left mr-1 font-medium">{legend}</legend>
      <div className="ds-segment">
        {options.map((option) => (
          <Button key={option} type="button" size="sm" variant="ghost" className="ds-segment-item"
            aria-pressed={option === value} onClick={() => onChange(option)}>
            {label(option)}
          </Button>
        ))}
      </div>
    </fieldset>
  );
}

export function FlowStory({ locale }: { locale: FlowLocale }) {
  const copy = flowMessages[locale];
  const [state, dispatch] = useReducer(flowReducer, initialFlow);
  const [frame, setFrame] = useState<0 | 1 | 2>(0);
  const [scale, setScale] = useState<(typeof scales)[number]>(100);
  const [sizes, setSizes] = useState(proposed);
  const [fit, setFit] = useState(true);
  const stage = useRef<HTMLDivElement>(null);
  const available = useAvailableWidth(stage);
  const conflictId = useId();
  const size = { ...frames[frame], scale: scale / 100 };
  const mode = flowMode(size);
  const viewport = flowViewport(size);
  const fitRatio = fit && available ? Math.min(1, available / size.width) : 1;
  const preset = sizes.chat === 12 && sizes.composer === 11 ? "proposed"
    : sizes.chat === 13 && sizes.composer === 12 ? "current" : null;
  const event = nextStage(state.stage);

  useEffect(() => {
    if (state.stage !== "saving") return;
    const timer = window.setTimeout(() => dispatch({ type: "settle" }), 600);
    return () => window.clearTimeout(timer);
  }, [state.stage]);

  useReplyTimer("doc", state.replies.doc, dispatch);
  useReplyTimer("chat", state.replies.chat, dispatch);

  const variables = Object.fromEntries(
    Object.entries(sizes).map(([key, value]) => [`--flow-${key}`, `${value}px`]),
  ) as CSSProperties;

  return (
    <div className="space-y-3">
      <section aria-label={copy.controls.label} className="ds-surface grid gap-3">
        <div className="flex flex-wrap gap-x-6 gap-y-2">
          <Segment legend={copy.controls.frame} options={[0, 1, 2] as const} value={frame} onChange={setFrame}
            label={(index) => `${frames[index].width}×${frames[index].height}`} />
          <Segment legend={copy.controls.scale} options={scales} value={scale} onChange={setScale}
            label={(value) => `${value}%`} />
          <Segment legend={copy.controls.view} options={["fit", "actual"] as const} value={fit ? "fit" : "actual"}
            onChange={(value) => setFit(value === "fit")} label={(value) => copy.controls[value]} />
          <Segment legend={copy.controls.type} options={["proposed", "current"] as const} value={preset}
            onChange={(value) => setSizes(value === "proposed" ? proposed : current)}
            label={(value) => copy.controls[value]} />
        </div>
        <details className="ds-control-text">
          <summary className="cursor-pointer">{copy.controls.areas}</summary>
          <div className="grid grid-cols-[repeat(auto-fill,minmax(9rem,1fr))] gap-2 pt-2">
            {(Object.keys(proposed) as SizeKey[]).map((key) => (
              <SizeInput key={key} label={copy.sizes[key]} value={sizes[key]} range={ranges[key]}
                onChange={(value) => setSizes((previous) => ({ ...previous, [key]: value }))} />
            ))}
          </div>
        </details>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t pt-3">
          <Button type="button" size="sm" disabled={!event} onClick={() => dispatch({ type: "advance" })}>
            {event ? copy.controls.next(copy.events[event] ?? event) : copy.controls.noNext}
          </Button>
          <Label htmlFor={conflictId} className="flex min-h-8 items-center gap-2">
            <Switch id={conflictId} checked={state.conflict}
              onCheckedChange={(value) => dispatch({ type: "conflict", value })} />
            {copy.controls.conflict}
          </Label>
          <p className="ds-meta" data-flow-layout={mode}>
            {copy.controls.layout(copy.controls.mode[mode], viewport.width, viewport.height)}
          </p>
        </div>
      </section>
      <div ref={stage} className={fit ? "min-w-0 overflow-hidden" : "min-w-0 overflow-x-auto"}>
        <FlowFrame state={state} copy={copy} dispatch={dispatch} mode={mode}
          label={copy.controls.frameLabel(size.width, size.height)}
          style={{ ...variables, width: viewport.width, height: viewport.height, zoom: size.scale * fitRatio }} />
      </div>
      <section aria-labelledby={`${conflictId}-log`} className="ds-surface space-y-2">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h3 id={`${conflictId}-log`} className="ds-heading">{copy.controls.log}</h3>
          <p className="ds-meta" data-flow-requests={state.requests}>{copy.controls.requests(state.requests)}</p>
        </div>
        {state.log.length === 0 ? (
          <p className="ds-meta">{copy.controls.empty}</p>
        ) : (
          <ol className="ds-body list-decimal space-y-1 pl-5">
            {state.log.map((entry, index) => <li key={index}>{describe(entry, copy)}</li>)}
          </ol>
        )}
      </section>
    </div>
  );
}
