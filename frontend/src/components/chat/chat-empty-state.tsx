"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { ArrowRight } from "lucide-react";
import type { MouseEventHandler } from "react";
import { Button } from "@/components/ui/button";
import { APP_NAME } from "@/lib/constants";

export function ChatEmptyState({
  onOpenWorkbench,
}: {
  onOpenWorkbench: MouseEventHandler<HTMLButtonElement>;
}) {
  const ui = useWorkspaceText();
  return (
    <div className="mx-auto w-full max-w-xl px-4 py-8 text-center sm:py-12">
      <p className="font-display inline-flex items-center gap-2 text-base font-bold tracking-tight">
        <span aria-hidden="true" className="bg-brand size-2 rounded-full" />
        {APP_NAME}
      </p>
      <h2 className="font-display text-foreground mt-4 text-2xl font-semibold tracking-tight break-keep md:text-3xl">{ui("한글 공지로 Excel 현황표를 갱신하세요")}
      </h2>
      <p className="text-muted-foreground mx-auto mt-3 max-w-sm text-sm leading-relaxed break-keep sm:text-base">{ui("HWP·HWPX에서 원문 근거를 고르고 Excel 셀 변경안을 검토한 뒤 확정하세요.")}
      </p>
      <Button
        type="button"
        size="lg"
        aria-haspopup="dialog"
        onClick={onOpenWorkbench}
        className="mt-6 min-h-11"
      >{ui("문서 작업 열기")}
        <ArrowRight aria-hidden="true" />
      </Button>
    </div>
  );
}
