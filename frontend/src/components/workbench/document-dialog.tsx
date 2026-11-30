"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useEffect, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { useConversations } from "@/hooks";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { ChatMessageFile } from "@/types";
import type {AttentionItem} from "./attention";
import {NoticeNavigation} from "./notice-run";
import { DocumentPanel } from "./document-panel";
import { RuntimePanel } from "./runtime-panel";
import { Notice, hintClass } from "./shared";

const tabPanelClass = "mt-0 min-h-0 min-w-0 overflow-y-auto px-4 pt-1 pb-4";
const tabClass = "min-w-0 grow wrap-anywhere whitespace-normal";

export type DocumentTarget = { roomId: string; runId?: string; source?: { id: string; filename: string } };

function RoomContent({ roomId, files, target, dirty, onDirty, onEditorOpen }: {
  roomId: string; files: ChatMessageFile[]; target?: DocumentTarget;
  dirty: boolean; onDirty: (dirty: boolean) => void; onEditorOpen: (open: boolean) => void;
}) {
  const ui = useWorkspaceText();
  const [tab, setTab] = useState("documents");
  return (
    <Tabs
      value={tab}
      onValueChange={(value) => { if (!dirty) setTab(value); }}
      className="grid min-h-0 min-w-0 grid-rows-[auto_minmax(0,1fr)]"
    >
      <TabsList aria-label={ui("문서 작업")} className="mx-4 my-2">
        <TabsTrigger value="documents" className={tabClass}>{ui("문서")}
        </TabsTrigger>
        <TabsTrigger value="runtime" disabled={dirty} className={tabClass}>{ui("실행 환경")}
        </TabsTrigger>
      </TabsList>
      <TabsContent value="documents" className={tabPanelClass}>
        <DocumentPanel
          roomId={roomId}
          files={files}
          snapshot={target?.source}
          selectedRunId={target?.runId}
          onEditorDirty={onDirty}
          onEditorOpen={onEditorOpen}
        />
      </TabsContent>
      <TabsContent value="runtime" className={tabPanelClass}>
        <RuntimePanel roomId={roomId} />
      </TabsContent>
    </Tabs>
  );
}

export function DocumentDialog({
  target,
  files,
  busy,
  open,
  onOpenChange,
  onCloseAutoFocus, onOpenNotice,
}: {
  target?: DocumentTarget;
  files: ChatMessageFile[];
  busy: boolean;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCloseAutoFocus: (event: Event) => void;
  onOpenNotice?: (target:AttentionItem)=>void;
}) {
  const ui = useWorkspaceText();
  const [dirty, setDirty] = useState(false);
  const [closing, setClosing] = useState(false);
  const [expanded, setExpanded] = useState(false);
  useEffect(() => {
    if (!dirty) return;
    function stop(event: BeforeUnloadEvent) { event.preventDefault(); }
    window.addEventListener("beforeunload", stop);
    return () => window.removeEventListener("beforeunload", stop);
  }, [dirty]);
  function changeOpen(value: boolean) {
    if (!value && dirty) setClosing(true);
    else {
      if (!value) setExpanded(false);
      onOpenChange(value);
    }
  }
  const { currentConversationId, createConversation, selectConversation } = useConversations();
  const create = useMutation({
    mutationFn: async () => {
      const room = await createConversation(ui("문서 작업"));
      if (!room) throw new Error("채팅방을 만들지 못했습니다. 로그인 상태를 확인해 주세요.");
      await selectConversation(room.id);
    },
  });
  return (
    <NoticeNavigation.Provider value={dirty?undefined:onOpenNotice}><Dialog open={open} onOpenChange={changeOpen}>
      <DialogContent
        onCloseAutoFocus={onCloseAutoFocus}
        className={`max-h-[calc(100dvh_-_1.5rem)] w-[calc(100%_-_1.5rem)] grid-rows-[auto_minmax(0,1fr)] gap-0 overflow-hidden p-0 ${expanded ? "h-[min(88dvh,56rem)] sm:max-w-6xl" : "h-[min(82dvh,48rem)] sm:max-w-2xl"}`}
      >
        <DialogHeader className="border-b px-4 py-3 pr-14 text-left">
          <DialogTitle className="text-title">{ui("문서 작업")}</DialogTitle>
          <DialogDescription>{ui("문서 검토와 예약 실행 기록을 이 채팅방에서 관리합니다.")}
          </DialogDescription>
          {closing && <div role="alert" className="flex flex-wrap items-center gap-2">
            <span>{ui("저장하지 않은 입력이 있습니다.")}</span>
            <Button type="button" variant="outline" onClick={() => setClosing(false)}>{ui("계속 수정")}</Button>
            <Button type="button" variant="ghost" onClick={() => {
              setClosing(false);
              setDirty(false);
              setExpanded(false);
              onOpenChange(false);
            }}>{ui("저장하지 않고 닫기")}</Button>
          </div>}
        </DialogHeader>
        {currentConversationId ? (
          <RoomContent key={currentConversationId + (target?.runId ?? target?.source?.id ?? "")}
            roomId={currentConversationId} files={files} dirty={dirty} onDirty={setDirty} onEditorOpen={setExpanded}
            target={target?.roomId === currentConversationId ? target : undefined} />
        ) : (
          <div className="min-w-0 space-y-4 overflow-auto p-4">
            <p className={hintClass}>{ui("작업을 저장할 채팅방을 만드세요. 기존 방은 대화 목록에서 열 수 있습니다.")}
            </p>
            <Button onClick={() => create.mutate()} disabled={busy || create.isPending}>{ui("작업용 채팅방 만들기")}
            </Button>
            <Notice error={create.error} />
          </div>
        )}
      </DialogContent>
    </Dialog></NoticeNavigation.Provider>
  );
}
