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
import type { DocumentRun } from "./shared";

const reviewId = "https://agent-kit.local/catalogs/document-review/v1/catalog.json";
const componentSchema = z.object({ targetRef: z.string() });
const RunContext = createContext<DocumentRun | null>(null);
const component = createComponentImplementation(
  { name: "VerifiedCellChange", schema: componentSchema },
  ({ props }) => {
    const run = useContext(RunContext);
    return run && props.targetRef ? (
      <VerifiedCellRow run={run} targetRef={props.targetRef} />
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

export function ReviewSurface({ run, onReady }: { run: DocumentRun; onReady?: () => void }) {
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
        {run.targets.map((t) => (
          <VerifiedCellRow key={t.target_ref} run={run} targetRef={t.target_ref} />
        ))}
      </>
    );
  return (
    <RunContext.Provider value={run}>
      {unbound}
      <div className="a2ui-host space-y-2" data-testid="document-review-surface">
        {surfaces.map((s) => (
          <A2uiSurface key={s.id} surface={s} />
        ))}
      </div>
    </RunContext.Provider>
  );
}
