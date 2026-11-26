"use client";

import { useEffect, useId, useRef, useState } from "react";
import { useLocale } from "next-intl";
import { FileSpreadsheet, TriangleAlert } from "lucide-react";
import { Button, Label, Switch } from "@/components/ui";
import { DocumentEvidence } from "./document-evidence";
import { documentMessages } from "./document-messages";

type Approval = "draft" | "saving" | "approved" | "conflict";

export function DocumentStory() {
  const copy = documentMessages[useLocale() === "ko" ? "ko" : "en"];
  const [approval, setApproval] = useState<Approval>("draft");
  const [reviewed, setReviewed] = useState(false);
  const [simulateConflict, setSimulateConflict] = useState(false);
  const evidenceButton = useRef<HTMLButtonElement>(null);
  const approvalButton = useRef<HTMLButtonElement>(null);
  const resetButton = useRef<HTMLButtonElement>(null);
  const moveFocusOnResult = useRef(false);
  const conflictId = useId();
  const requirementId = useId();

  useEffect(() => {
    if (approval !== "saving") return;
    const timeout = window.setTimeout(() => {
      moveFocusOnResult.current = document.activeElement === approvalButton.current;
      setApproval(simulateConflict ? "conflict" : "approved");
    }, 600);
    return () => window.clearTimeout(timeout);
  }, [approval, simulateConflict]);

  useEffect(() => {
    if ((approval === "approved" || approval === "conflict") && moveFocusOnResult.current) {
      resetButton.current?.focus();
      moveFocusOnResult.current = false;
    }
  }, [approval]);

  const approved = approval === "approved";
  const conflict = approval === "conflict";
  const canApprove = reviewed && approval === "draft";
  const status = approved ? copy.saved : conflict ? copy.conflict : "";

  return (
    <div className="space-y-4">
      <article className="ds-surface space-y-4">
        <div className="space-y-1">
          <p className="ds-body">{approved ? copy.approved : copy.draft}</p>
          <h3 className="ds-heading flex items-start gap-2 break-all">
            <FileSpreadsheet aria-hidden="true" className="mt-1 size-4 shrink-0" />
            master.xlsx
          </h3>
          <p className="ds-body">
            {copy.current} <strong>{approved ? "v2" : "v1"}</strong>
          </p>
        </div>
        <div className="space-y-3 border-t pt-4">
          <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
            <h4 className="ds-code font-semibold">Sheet1!B4</h4>
            <span className="ds-body">{copy.baseline} v1</span>
          </div>
          <p className={reviewed ? "ds-body ds-status-success" : "ds-body ds-status-warning"}>
            {reviewed ? copy.reviewedTarget : copy.reviewTarget}
          </p>
          <dl className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,7.5rem),1fr))] gap-2">
            {[
              { label: copy.before, value: "12,000" },
              { label: copy.proposed, value: "15,000" },
            ].map(({ label, value }) => (
              <div key={label} className="bg-muted min-w-0 space-y-1 rounded-lg p-3">
                <dt className="ds-meta text-muted-foreground">{label}</dt>
                <dd className="ds-body font-mono font-semibold tabular-nums">{value}</dd>
                <dd className="ds-meta text-muted-foreground">{copy.number}</dd>
              </div>
            ))}
          </dl>
          <DocumentEvidence
            copy={copy}
            onReviewed={() => setReviewed(true)}
            reviewed={reviewed}
            triggerRef={evidenceButton}
          />
        </div>
        <div className="space-y-3 border-t pt-4">
          {approval === "draft" && (
            <Label htmlFor={conflictId} className="flex min-h-8 cursor-pointer items-center gap-2">
              <Switch
                id={conflictId}
                className="h-6"
                checked={simulateConflict}
                onCheckedChange={setSimulateConflict}
              />
              {copy.conflictSwitch}
            </Label>
          )}
          {(approval === "draft" || approval === "saving") && (
            <>
              {!reviewed && (
                <p id={requirementId} className="ds-body">
                  {copy.reviewFirst}
                </p>
              )}
              <Button
                ref={approvalButton}
                type="button"
                className="ds-control-box ds-confirmation-control aria-disabled:cursor-not-allowed aria-disabled:opacity-50"
                aria-disabled={!canApprove}
                aria-describedby={reviewed ? undefined : requirementId}
                onClick={() => {
                  if (canApprove) setApproval("saving");
                }}
              >
                {approval === "saving" ? copy.saving : copy.approve}
              </Button>
            </>
          )}
          <div role="status">
            {status && (
              <p className={conflict ? "ds-body ds-status-danger" : "ds-body ds-status-success"}>
                {conflict && <TriangleAlert aria-hidden="true" className="mr-1 inline size-4" />}
                {status}
              </p>
            )}
          </div>
          {(approved || conflict) && (
            <Button
              ref={resetButton}
              type="button"
              variant="outline"
              className="ds-outline-action ds-control-box"
              onClick={() => {
                setApproval("draft");
                setReviewed(false);
                setSimulateConflict(false);
                evidenceButton.current?.focus();
              }}
            >
              {copy.reset}
            </Button>
          )}
        </div>
      </article>
    </div>
  );
}
