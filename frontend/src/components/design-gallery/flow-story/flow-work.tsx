"use client";

import { useEffect, useRef, type CSSProperties, type MouseEvent } from "react";

import { Button } from "@/components/ui";
import type { OpenWork } from "./flow-chat";
import { FlowFiles } from "./flow-lists";
import { FlowReview } from "./flow-review";
import type { FlowCopy } from "./messages";
import { useEscape } from "./use-escape";
import { nextStage, type FlowAction, type FlowState, type WorkTab } from "./scenario";

interface FlowWorkProps {
  state: FlowState;
  copy: FlowCopy;
  dispatch: (action: FlowAction) => void;
  onOpen: OpenWork;
  onClose: () => void;
  onFile: (event: MouseEvent<HTMLElement>, file: "notice" | "tracker") => void;
  filesDocked: boolean;
  collapsible: boolean;
  collapsed: boolean;
  hidden: boolean;
  style: CSSProperties;
}

export function FlowWork(props: FlowWorkProps) {
  const { state, copy, dispatch, onOpen, onClose, onFile, filesDocked, collapsible, collapsed, hidden, style } = props;
  const root = useRef<HTMLElement>(null);
  const tab: WorkTab = state.work.tab === "files" && filesDocked ? state.work.detail : state.work.tab;
  const tabs: WorkTab[] = ["review", "preview", "run", ...(filesDocked ? [] : (["files"] as const))];
  const runStep = state.stage === "attached" ? 0 : state.stage === "notice" ? 1 : nextStage(state.stage) ? 2 : 3;
  const { focus } = state;
  useEscape(root, onClose);

  useEffect(() => {
    if (focus.request === 0) return;
    const target = root.current?.querySelector<HTMLElement>(`[data-focus-target="${focus.target}"]`);
    target?.focus({ preventScroll: focus.target !== "evidence" });
    if (focus.target === "evidence") target?.scrollIntoView?.({ block: "center" });
  }, [focus]);

  return (
    <section
      ref={root}
      aria-label={copy.app.work}
      hidden={hidden}
      style={style}
      className="bg-card flex min-h-0 min-w-0 flex-col"
    >
      <div className="flex flex-wrap items-center gap-2 border-b px-2 py-1.5">
        <div role="group" aria-label={copy.app.work} className="ds-segment">
          {tabs.map((value) => (
            <Button key={value} type="button" size="compact" variant="ghost" aria-pressed={tab === value}
              className="ds-segment-item" onClick={() => dispatch({ type: "openWork", tab: value, focus: false })}>
              {copy.app.tabs[value]}
            </Button>
          ))}
        </div>
        <div className="ml-auto flex gap-1">
          {collapsible && (
            <Button type="button" size="compact" variant="ghost" aria-expanded={!collapsed}
              onClick={() => dispatch({ type: "collapse" })}>
              {collapsed ? copy.app.expand : copy.app.collapse}
            </Button>
          )}
          <Button type="button" size="compact" variant="ghost" onClick={onClose}>{copy.app.close}</Button>
        </div>
      </div>
      <div hidden={collapsed} className="flow-panel min-h-0 flex-1 overflow-y-auto p-3">
        <div hidden={tab !== "review"}>
          <FlowReview state={state} copy={copy} dispatch={dispatch} onOpen={onOpen} />
        </div>
        <article hidden={tab !== "preview"} className="space-y-2">
          <h4 data-focus-target="preview" tabIndex={-1} className="flow-heading wrap-anywhere">{copy.names.notice}</h4>
          <p className="flow-meta">{copy.notice.title}</p>
          {copy.notice.paragraphs.map((text, index) => index === 1 ? (
            <p key={text} data-focus-target="evidence" tabIndex={-1} className="bg-status-warning/10 rounded-md p-2">
              <span className="flow-meta mr-1.5 font-medium">{copy.notice.evidence}</span>{text}
            </p>
          ) : <p key={text}>{text}</p>)}
          {nextStage(state.stage) === null && (
            <Button type="button" size="compact" variant="outline" onClick={(event) => onOpen(event, "review")}>
              {copy.review.back}
            </Button>
          )}
        </article>
        <div hidden={tab !== "run"} className="space-y-2">
          <h4 data-focus-target="run" tabIndex={-1} className="flow-heading">{copy.run.title}</h4>
          <ol className="flow-code space-y-1">
            {copy.run.steps.map((step, index) => (
              <li key={step} className={index < runStep ? "" : "text-muted-foreground"}>
                {index < runStep ? "✓" : "·"} {step}
              </li>
            ))}
          </ol>
        </div>
        {!filesDocked && (
          <div hidden={tab !== "files"}>
            <h4 data-focus-target="files" tabIndex={-1} className="flow-heading">{copy.app.files}</h4>
            <FlowFiles state={state} copy={copy} onSelect={onFile} />
          </div>
        )}
      </div>
    </section>
  );
}
