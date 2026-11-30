"use client";

import { FileText } from "lucide-react";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { Button } from "@/components/ui/button";
import { useSessionDock } from "@/components/workbench/session-dock";
import { roomPath, useWorkbenchData } from "@/components/workbench/shared";
import { ChatDetailPanel } from "./chat-detail-panel";

export function WorkspaceFiles({ room, invoker, onSelect, onClose }: {
  room: string;
  invoker: HTMLElement | null;
  onSelect: (filename: string) => void;
  onClose: () => void;
}) {
  const ui = useWorkspaceText();
  const dock = useSessionDock();
  const files = useWorkbenchData<{ items: { name: string }[] }>(roomPath(room) + "/workspace", 4000);
  const rows = files.data?.items ?? [];
  return (
    <ChatDetailPanel title={ui("작업 파일")} closeLabel={ui("작업 파일 닫기")}
      invoker={invoker} docked={dock.wide} width={360} onClose={onClose}>
      <div className="min-h-0 min-w-0 flex-1 overflow-auto overscroll-contain p-2">
        {files.isPending && <p role="status" className="text-meta text-muted-foreground p-2">{ui("Loading…")}</p>}
        {files.isError && <Button type="button" variant="ghost" size="sm" onClick={() => void files.refetch()}>
          {ui("작업 파일 다시 불러오기")}
        </Button>}
        {files.isSuccess && !rows.length && <p className="text-meta text-muted-foreground p-2">{ui("이 대화에 작업 파일이 없습니다.")}</p>}
        <ul>
          {rows.map((file) => <li key={file.name}>
            <Button type="button" variant="ghost" size="sm" className="w-full min-w-0 justify-start gap-2"
              title={file.name} onClick={() => onSelect(file.name)}>
              <FileText aria-hidden="true" />
              <span className="truncate">{file.name}</span>
            </Button>
          </li>)}
        </ul>
      </div>
    </ChatDetailPanel>
  );
}
