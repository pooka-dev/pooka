"use client";

import { FileText } from "lucide-react";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { Button } from "@/components/ui/button";
import { roomPath, useWorkbenchData } from "@/components/workbench/shared";
import { ChatDetailPanel } from "./chat-detail-panel";

export function WorkspaceFiles({ room, invoker, onSelect, onClose, selected, docked, width, parked }: {
  room: string;
  invoker: HTMLElement | null;
  onSelect: (filename: string, invoker: HTMLElement) => void;
  onClose: () => void;
  selected?: string;
  docked: boolean;
  width: number;
  parked: boolean;
}) {
  const ui = useWorkspaceText();
  const files = useWorkbenchData<{ items: { name: string }[] }>(roomPath(room) + "/workspace", 4000);
  const rows = files.data?.items ?? [];
  return (
    <ChatDetailPanel title={ui("작업 파일")} closeLabel={ui("작업 파일 닫기")}
      panelId="workspace-files" invoker={invoker} docked={docked} width={width} parked={parked} onClose={onClose}>
      <div className="min-h-0 min-w-0 flex-1 overflow-auto overscroll-contain p-2">
        {files.isPending && <p role="status" className="text-meta text-muted-foreground p-2">{ui("Loading…")}</p>}
        {files.isError && <Button type="button" variant="ghost" size="sm" onClick={() => void files.refetch()}>
          {ui("작업 파일 다시 불러오기")}
        </Button>}
        {files.isSuccess && !rows.length && <p className="text-meta text-muted-foreground p-2">{ui("이 대화에 작업 파일이 없습니다.")}</p>}
        <ul>
          {rows.map((file) => <li key={file.name}>
            <Button type="button" variant={selected === file.name ? "secondary" : "ghost"}
              size="sm" className="w-full min-w-0 justify-start gap-2"
              aria-current={selected === file.name || undefined}
              title={file.name} onClick={(event) => onSelect(file.name, event.currentTarget)}>
              <FileText aria-hidden="true" />
              <span className="truncate">{file.name}</span>
            </Button>
          </li>)}
        </ul>
      </div>
    </ChatDetailPanel>
  );
}
