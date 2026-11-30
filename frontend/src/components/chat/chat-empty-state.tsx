"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { ChevronRight, FileSpreadsheet } from "lucide-react";
import type { MouseEventHandler } from "react";
import { Button } from "@/components/ui/button";
import styles from "./conversation-layout.module.css";

export function ChatEmptyState({
  onOpenWorkbench,
}: {
  onOpenWorkbench: MouseEventHandler<HTMLButtonElement>;
}) {
  const ui = useWorkspaceText();
  return (
    <div className="pt-3 sm:pt-6">
      <Button
        type="button"
        variant="ghost"
        size="sm"
        aria-label={ui("문서 작업 열기")}
        aria-describedby="draft-document-formats"
        aria-haspopup="dialog"
        onClick={onOpenWorkbench}
        className={`${styles.documentRow} border-workspace-divider w-full justify-start gap-3 rounded-md border px-3 text-left`}
      >
        <FileSpreadsheet aria-hidden="true" className="text-muted-foreground" />
        <span className="grid min-w-0 flex-1 gap-0.5">
          <span>{ui("문서 작업 열기")}</span>
          <span id="draft-document-formats" className="text-meta text-muted-foreground font-normal">
            HWP · HWPX → XLSX
          </span>
        </span>
        <ChevronRight aria-hidden="true" className="text-muted-foreground" />
      </Button>
    </div>
  );
}
