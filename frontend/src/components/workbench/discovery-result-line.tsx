"use client";

import { useEffect, useRef } from "react";
import { X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useWorkspaceText, type WorkspaceText } from "@/lib/workspace-copy";

export function discoveryResultText(ui: WorkspaceText, added: number, failed: number) {
  return ui("{0}개 연동 · {1}개 실패", [added, failed]);
}

/**
 * "{n}개 연동 · {m}개 실패" after enabling discovered items, with a way to see why (PD-41, PD-49).
 * The caller keeps a live region mounted for the announcement, since this line comes and goes.
 */
export function DiscoveryResultLine({
  added,
  failed,
  focusDetails = false,
  onDetails,
  onClose,
}: {
  added: number;
  failed: number;
  /** Move focus to 자세히 when the user started the enable, so the result is not missed. */
  focusDetails?: boolean;
  onDetails: (invoker: HTMLElement) => void;
  onClose: () => void;
}) {
  const ui = useWorkspaceText();
  const details = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (focusDetails) details.current?.focus();
  }, [focusDetails]);

  return (
    <div className="border-workspace-divider bg-card rounded-card flex flex-wrap items-center justify-between gap-2 border px-3 py-2">
      <span className="text-meta min-w-0">{discoveryResultText(ui, added, failed)}</span>
      <div className="flex items-center gap-1">
        <Button
          ref={details}
          type="button"
          size="compact"
          variant="outline"
          onClick={(event) => onDetails(event.currentTarget)}
        >
          {ui("Details")}
        </Button>
        <Button type="button" size="icon-sm" variant="ghost" aria-label={ui("닫기")} onClick={onClose}>
          <X aria-hidden="true" />
        </Button>
      </div>
    </div>
  );
}
