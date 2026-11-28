"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { ArrowUpRight, Check, FileSpreadsheet, ListChecks } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { cn } from "@/lib/utils";

export type PrototypeDraft = {
  id: string;
  filename: string;
  sheet: string;
  sourceTitle: string;
  changes: { cell: string; field: string; before: string; after: string }[];
};

type DraftCardProps = {
  draft: PrototypeDraft;
  approved: boolean;
  onApprove: () => void;
  onOpenSource: () => void;
};

const previewLimit = 3;
const secondaryButton =
  "border-[#414955] bg-[#272d35] text-[#edf0f5] hover:bg-[#363d48] hover:text-white focus-visible:ring-[#8ee0b9]";

function DraftDiffTable({
  changes,
  className,
}: {
  changes: PrototypeDraft["changes"];
  className?: string;
}) {
  const ui = useWorkspaceText();
  return (
    <div className={cn("overflow-auto rounded-lg border border-[#303640] bg-[#1b2027]", className)}>
      <table className="w-full table-fixed border-collapse text-left text-xs">
        <thead className="bg-[#262c34] text-[#a4adbb]">
          <tr>
            <th scope="col" className="w-[32%] px-3 py-2 font-medium">{ui("셀 · 항목")}
            </th>
            <th scope="col" className="w-[34%] px-3 py-2 font-medium">{ui("변경 전")}
            </th>
            <th scope="col" className="w-[34%] px-3 py-2 font-medium">{ui("변경 후")}
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-[#303640]">
          {changes.map((change) => (
            <tr key={change.cell}>
              <th scope="row" className="px-3 py-2 align-top font-medium text-[#d5dbe5]">
                <span className="inline-block min-w-9 rounded bg-[#2b323c] px-1.5 text-center font-mono text-[10px] leading-5 text-[#bdc6d4]">
                  {change.cell}
                </span>
                <span className="ml-1.5 break-words">{change.field}</span>
              </th>
              <td className="break-words px-3 py-2 align-top leading-5 text-[#a4adbb]">
                {change.before}
              </td>
              <td className="break-words px-3 py-2 align-top leading-5 font-medium text-[#8ee0b9]">
                {change.after}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function DraftCard({ draft, approved, onApprove, onOpenSource }: DraftCardProps) {
  const ui = useWorkspaceText();
  const hiddenCount = draft.changes.length - previewLimit;

  return (
    <section
      aria-label={ui("Excel 변경안")}
      className="min-w-0 overflow-hidden rounded-xl border border-[#303640] bg-[#20242b] text-[#e8ecf2] shadow-sm"
    >
      <div className="flex items-center gap-3 px-4 py-3">
        <span className="grid size-9 shrink-0 place-items-center rounded-lg border border-[#384e45] bg-[#2a3935] text-[#8ee0b9]">
          <FileSpreadsheet aria-hidden="true" className="size-[18px]" />
        </span>
        <div className="min-w-0 flex-1">
          <h3 className="truncate text-sm leading-5 font-semibold" title={draft.filename}>
            {draft.filename}
          </h3>
          <p className="truncate text-xs leading-4 text-[#a4adbb]">
            {draft.sheet} <span aria-hidden="true">·</span>{ui("셀 {0}개 변경", [draft.changes.length])}
          </p>
        </div>
        <div aria-live="polite" className="shrink-0">
          <Badge
            variant="outline"
            className={cn(
              "gap-1 whitespace-nowrap rounded-full px-2.5 py-0.5 text-[11px] font-medium",
              approved
                ? "border-[#3b5c4f] bg-[#293c34] text-[#8ee0b9]"
                : "border-[#554c38] bg-[#352f25] text-[#ebcf97]",
            )}
          >
            {approved && <Check aria-hidden="true" className="size-3" />}
            {approved ? ui("확정됨") : ui("검토 대기")}
          </Badge>
        </div>
      </div>

      <div className="px-4">
        <DraftDiffTable changes={draft.changes.slice(0, previewLimit)} />
        {hiddenCount > 0 && (
          <p className="mt-2 text-xs text-[#a4adbb]">{ui("검토 화면에서 {0}개 변경을 더 확인할 수 있습니다.", [hiddenCount])}
          </p>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
        <Button
          type="button"
          variant="ghost"
          size="sm"
          title={draft.sourceTitle}
          onClick={onOpenSource}
          className="gap-1.5 px-1.5 text-[#b9c3d1] hover:bg-[#2b313b] hover:text-[#f3f5f8] focus-visible:ring-[#8ee0b9] [&_svg]:size-3.5"
        >{ui("출처 보기")} <ArrowUpRight aria-hidden="true" />
        </Button>
        <Dialog>
          <DialogTrigger asChild>
            <Button type="button" variant="outline" size="sm" className={secondaryButton}>
              <ListChecks aria-hidden="true" />
              {approved ? ui("확정본 보기") : ui("변경안 검토")}
            </Button>
          </DialogTrigger>
          <DialogContent className="w-[calc(100%_-_2rem)] max-w-xl gap-5 rounded-xl border-[#343c48] bg-[#20242b] text-[#e8ecf2] shadow-2xl [&>button]:bg-[#303640] [&>button]:p-1 [&>button]:text-[#dbe1e9] [&>button]:focus:ring-[#8ee0b9] [&>button]:data-[state=open]:bg-[#303640] [&>button]:data-[state=open]:text-[#dbe1e9]">
            <DialogHeader className="pr-6 text-left">
              <DialogTitle className="leading-6">
                {approved ? ui("확정본 변경 내역") : ui("Excel 변경안 검토")}
              </DialogTitle>
              <DialogDescription className="break-words text-[#a4adbb]">
                {draft.filename} · {draft.sheet}
              </DialogDescription>
            </DialogHeader>

            <DraftDiffTable changes={draft.changes} className="max-h-[50dvh]" />

            <p className="text-xs leading-5 text-[#a4adbb]">{ui("근거 자료")} <span className="ml-1 text-[#d5dbe5]">{draft.sourceTitle}</span>
            </p>
            <DialogFooter className="gap-2 sm:space-x-0">
              <DialogClose asChild>
                <Button type="button" variant="outline" className={secondaryButton}>
                  {approved ? ui("닫기") : ui("나중에 검토")}
                </Button>
              </DialogClose>
              {!approved && (
                <DialogClose asChild>
                  <Button
                    type="button"
                    onClick={onApprove}
                    className="bg-[#8ee0b9] font-semibold text-[#12291e] hover:bg-[#a4eac8] focus-visible:ring-[#8ee0b9]"
                  >
                    <Check aria-hidden="true" />{ui("확정하기")}
                  </Button>
                </DialogClose>
              )}
            </DialogFooter>
          </DialogContent>
        </Dialog>
      </div>
    </section>
  );
}
