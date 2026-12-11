"use client";

import { X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useWorkspaceText } from "@/lib/workspace-copy";

/** "{n}개 연동 · {m}개 실패" after enabling discovered items, with a way to see why (PD-41, PD-49). */
export function DiscoveryResultLine({
  added,
  failed,
  onDetails,
  onClose,
}: {
  added: number;
  failed: number;
  onDetails: (invoker: HTMLElement) => void;
  onClose: () => void;
}) {
  const ui = useWorkspaceText();
  return (
    <div
      role="status"
      className="border-workspace-divider bg-card rounded-card flex flex-wrap items-center justify-between gap-2 border px-3 py-2"
    >
      <span className="text-meta min-w-0">{ui("{0}개 연동 · {1}개 실패", [added, failed])}</span>
      <div className="flex items-center gap-1">
        <Button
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
