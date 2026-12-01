"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { Clock, FileCheck2, FileSpreadsheet } from "lucide-react";
import type { MouseEventHandler } from "react";
import { Button } from "@/components/ui/button";

export function ChatEmptyState({
  onOpenWorkbench,
  onOpenSchedules,
  onOpenApproved,
  approvedName,
}: {
  onOpenWorkbench: MouseEventHandler<HTMLButtonElement>;
  onOpenSchedules: () => void;
  onOpenApproved?: () => void;
  approvedName?: string;
}) {
  const ui = useWorkspaceText();
  const actions = [
    { icon: FileSpreadsheet, name: ui("문서 작업 열기"), label: ui("문서 작업"), detail: "HWP · HWPX → XLSX", open: onOpenWorkbench },
    { icon: Clock, name: ui("예약 열기"), label: ui("예약"), detail: ui("예정된 작업 확인"), open: onOpenSchedules },
    { icon: FileCheck2, name: ui("최근 확정본"), label: ui("최근 확정본"), detail: approvedName ?? ui("확정본 없음"), open: onOpenApproved },
  ];
  return (
    <div className="grid min-w-0 grid-cols-[repeat(auto-fit,minmax(min(100%,10rem),1fr))] gap-2">
      {actions.map(({ icon: Icon, name, label, detail, open }) => (
        <Button key={name} type="button" variant="ghost" size="sm" aria-label={name}
          disabled={!open} onClick={open}
          className="border-workspace-divider h-auto min-w-0 justify-start gap-2 rounded-md border px-2.5 py-2 text-left">
          <Icon className="text-muted-foreground" aria-hidden="true" />
          <span className="grid min-w-0 grow">
            <span className="wrap-anywhere leading-4">{label}</span>
            <span className="text-meta text-muted-foreground truncate font-normal">{detail}</span>
          </span>
        </Button>
      ))}
    </div>
  );
}
