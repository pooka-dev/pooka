"use client";

import { useEffect, useRef, type RefObject } from "react";

import { Button, Checkbox } from "@/components/ui";
import type { OpenWork } from "./flow-chat";
import type { FlowCopy } from "./messages";
import { flowCells, nextStage, type FlowAction, type FlowState } from "./scenario";

interface FlowReviewProps {
  state: FlowState;
  copy: FlowCopy;
  dispatch: (action: FlowAction) => void;
  onOpen: OpenWork;
}

export function FlowReview({ state, copy, dispatch, onOpen }: FlowReviewProps) {
  const ready = nextStage(state.stage) === null;
  const editable = state.stage === "review";
  const count = state.selected.length;
  const result = useRef<HTMLElement>(null);
  const approving = useRef(false);

  useEffect(() => {
    if ((state.stage === "approved" || state.stage === "conflict") && approving.current) {
      approving.current = false;
      const active = document.activeElement;
      const panel = result.current?.closest("section");
      if (active === document.body || (active && panel?.contains(active))) result.current?.focus();
    }
  }, [state.stage]);

  return (
    <div className="space-y-3">
      <div>
        <h4 data-focus-target="review" tabIndex={-1} className="flow-heading">
          {state.approved ? copy.review.approvedTitle(state.approved) : copy.review.title}
        </h4>
        <p className="flow-meta">
          {state.approved ? copy.review.approvedBase(state.base, state.approved) : copy.review.base(state.base)}
          {" · "}{copy.review.evidence}
        </p>
      </div>
      {!ready ? (
        <p className="text-muted-foreground">{copy.review.empty}</p>
      ) : (
        <>
          <fieldset className="space-y-1.5">
            <legend className="flow-status mb-1.5 font-medium">{copy.review.cells}</legend>
            {flowCells.map((cell) => {
              const value = cell.after ?? copy.cells.noteValue;
              const id = `flow-cell-${cell.ref.replace("!", "-")}`;
              return (
                <div key={cell.ref} data-current={state.current === cell.ref || undefined}
                  className="data-current:border-ring rounded-md border p-2">
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <Checkbox id={id} checked={state.selected.includes(cell.ref)} disabled={!editable}
                      onCheckedChange={() => dispatch({ type: "toggleCell", ref: cell.ref })} />
                    <label htmlFor={id} className="flex flex-wrap items-baseline gap-x-2">
                      <span className="flow-code">{cell.ref}</span>
                      <span>{cell.item} {copy.cells[cell.field]}</span>
                    </label>
                  </div>
                  <p className="mt-1 tabular-nums">
                    <span className="sr-only">{copy.review.before} </span>{cell.before}
                    <span aria-hidden> → </span>
                    <span className="sr-only">{copy.review.after} </span><strong>{value}</strong>
                  </p>
                </div>
              );
            })}
          </fieldset>
          <div className="bg-muted space-y-1 rounded-md p-2">
            <p className="flow-meta">{copy.review.sourceOf(state.current)}</p>
            <Button type="button" variant="link" className="h-auto min-h-0 p-0 text-[length:inherit]"
              onClick={(event) => onOpen(event, "preview", true)}>
              {copy.review.source}
            </Button>
          </div>
          {state.stage === "approved" && (
            <p ref={result as RefObject<HTMLParagraphElement | null>} tabIndex={-1} className="ds-status-success">
              {copy.review.approved(state.approved ?? state.base)}
            </p>
          )}
          {state.stage === "conflict" && (
            <div className="space-y-2">
              <p className="ds-status-danger">{copy.review.conflict}</p>
              <Button ref={result as RefObject<HTMLButtonElement | null>} type="button" size="decision"
                onClick={() => dispatch({ type: "latest" })}>
                {copy.review.latest}
              </Button>
            </div>
          )}
          {(editable || state.stage === "saving") && (
            <div className="bg-card sticky -bottom-3 -mx-3 space-y-1.5 border-t px-3 py-3">
              {count === 0 && <p className="ds-status-warning">{copy.review.none}</p>}
              <Button type="button" size="decision" aria-disabled={count === 0 || !editable}
                className="aria-disabled:cursor-not-allowed aria-disabled:opacity-50"
                onClick={() => {
                  if (!editable || count === 0) return;
                  approving.current = true;
                  dispatch({ type: "approve" });
                }}>
                {editable ? copy.review.approve(count) : copy.review.saving}
              </Button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
