"use client";

import { createContext, useContext, useEffect, useMemo } from "react";
import { z } from "zod";
import {
  A2uiSurface,
  createComponentImplementation,
  type ReactCatalogComponent,
} from "@a2ui/react";
import { Catalog, MessageProcessor } from "@a2ui/web_core";
import { ROW_KEY_UNBOUND_MESSAGE, VerifiedCellRow } from "./verified-cell-row";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { checkboxClass, type DocumentRun } from "./shared";

const reviewId = "https://agent-kit.local/catalogs/document-review/v1/catalog.json";
const componentSchema = z.object({ targetRef: z.string() });
type Selection = { excluded: ReadonlySet<string>; disabled: boolean; toggle: (targetRef: string) => void };

const RunContext = createContext<{ run: DocumentRun; selection?: Selection } | null>(null);
const component = createComponentImplementation(
  { name: "VerifiedCellChange", schema: componentSchema },
  ({ props }) => {
    const review = useContext(RunContext);
    return review && props.targetRef ? (
      <ReviewRow {...review} targetRef={props.targetRef} />
    ) : null;
  },
);
const catalog = new Catalog(reviewId, "1.0", [component]);

const create = z
  .object({
    version: z.literal("1.0"),
    createSurface: z.object({ surfaceId: z.string(), catalogId: z.literal(reviewId) }).strict(),
  })
  .strict();
const update = z
  .object({
    version: z.literal("1.0"),
    updateComponents: z
      .object({
        surfaceId: z.string(),
        components: z.tuple([
          componentSchema
            .extend({ id: z.literal("root"), component: z.literal("VerifiedCellChange") })
            .strict(),
        ]),
      })
      .strict(),
  })
  .strict();

function ReviewRow({ run, targetRef, selection }: { run: DocumentRun; targetRef: string; selection?: Selection }) {
  const ui = useWorkspaceText();
  const target = run.targets.find((item) => item.target_ref === targetRef);
  const selectable = target && selection && run.changes.some((item) => item.target_ref === targetRef);
  return (
    <div className="space-y-1">
      {selectable && (
        <label className="text-body flex min-h-9 items-center gap-2">
          <input type="checkbox" className={checkboxClass} checked={!selection.excluded.has(targetRef)}
            disabled={selection.disabled} onChange={() => selection.toggle(targetRef)} />
          {ui("{0} · {1} 반영", [target.sheet, target.cell])}
        </label>
      )}
      <VerifiedCellRow run={run} targetRef={targetRef} />
    </div>
  );
}

export function ReviewSurface({ run, onReady, selection }: { run: DocumentRun; onReady?: () => void; selection?: Selection }) {
  const ui = useWorkspaceText();
  useEffect(() => { onReady?.(); }, [onReady]);
  const surfaces = useMemo(() => {
    const frames = run.a2ui ?? [];
    if (frames.length !== run.changes.length * 2) return null;
    // Local review has its own catalog. It cannot invoke tools, change files or send chat messages.
    const processor = new MessageProcessor<ReactCatalogComponent>([catalog as never], () => {});
    const seen = new Set<string>();
    try {
      for (let i = 0; i < frames.length; i += 2) {
        const begin = create.parse(frames[i]);
        const contents = update.parse(frames[i + 1]);
        const ref = contents.updateComponents.components[0].targetRef;
        const id = "run-" + run.id + (frames.length > 2 ? "-" + ref : "");
        if (
          seen.has(ref) ||
          !run.targets.some((t) => t.target_ref === ref) ||
          !run.changes.some((c) => c.target_ref === ref) ||
          begin.createSurface.surfaceId !== id ||
          contents.updateComponents.surfaceId !== id
        )
          return null;
        seen.add(ref);
        processor.processMessages([begin, contents] as never);
      }
      return Array.from(processor.model.surfacesMap.values());
    } catch {
      return null;
    }
  }, [run]);

  // Without an approved identifier column rows are not compared: one notice for the whole run.
  // A run saved before the diagnostic existed still has `unbound` changes.
  const isUnbound =
    run.diagnostics.includes("ROW_KEY_UNBOUND") ||
    run.changes.some((change) => change.grounding === "unbound");
  const unbound = isUnbound && (
    <p
      role="status"
      className="text-body text-status-warning font-medium"
      data-testid="row-key-unbound"
    >
      {ui(ROW_KEY_UNBOUND_MESSAGE)}
    </p>
  );
  if (!surfaces?.length)
    return (
      <>
        {unbound}
        {run.targets.filter((target) => run.status !== "APPROVED" || run.changes.some((change) => change.target_ref === target.target_ref)).map((t) => (
          <ReviewRow key={t.target_ref} run={run} targetRef={t.target_ref} selection={selection} />
        ))}
      </>
    );
  return (
    <RunContext.Provider value={{ run, selection }}>
      {unbound}
      <div className="a2ui-host space-y-2" data-testid="document-review-surface">
        {surfaces.map((s) => (
          <A2uiSurface key={s.id} surface={s} />
        ))}
      </div>
    </RunContext.Provider>
  );
}
