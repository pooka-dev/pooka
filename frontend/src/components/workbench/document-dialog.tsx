"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useEffect, useState } from "react";
import { useFilePreviewStore } from "@/stores/file-preview-store";
import { useMutation } from "@tanstack/react-query";
import { useConversationStore } from "@/stores/conversation-store";
import { Button } from "@/components/ui/button";
import { ChatDetailPanel, returnPanelFocus } from "@/components/chat/chat-detail-panel";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { ChatMessageFile } from "@/types";
import type {AttentionItem} from "./attention";
import {NoticeNavigation} from "./notice-run";
import { DocumentPanel } from "./document-panel";
import { RuntimePanel } from "./runtime-panel";
import { Notice, hintClass } from "./shared";

const tabPanelClass = "mt-0 min-h-0 min-w-0 scroll-pt-16 overflow-y-auto px-4 pt-1 pb-4";
const tabClass = "min-w-0 grow wrap-anywhere whitespace-normal";

export type DocumentTarget = { roomId: string; runId?: string; source?: { id: string; filename: string } };

function RoomContent({ roomId, files, target, dirty, onDirty }: {
  roomId: string; files: ChatMessageFile[]; target?: DocumentTarget;
  dirty: boolean; onDirty: (dirty: boolean) => void;
}) {
  const ui = useWorkspaceText();
  const [tab, setTab] = useState("documents");
  return (
    <Tabs
      value={tab}
      onValueChange={(value) => { if (!dirty) setTab(value); }}
      className="grid min-h-0 min-w-0 flex-1 grid-rows-[auto_minmax(0,1fr)]"
    >
      <TabsList aria-label={ui("문서 작업")} className="mx-4 my-2">
        <TabsTrigger value="documents" className={tabClass}>{ui("문서")}
        </TabsTrigger>
        <TabsTrigger value="runtime" disabled={dirty} className={tabClass}>{ui("실행 환경")}
        </TabsTrigger>
      </TabsList>
      {/* Omit Radix tabIndex=0 on scrollable panels with focusable children so WebKit mousedown on checkboxes does not jump scroll. */}
      <TabsContent value="documents" tabIndex={undefined} className={tabPanelClass}>
        <DocumentPanel
          roomId={roomId}
          files={files}
          snapshot={target?.source}
          selectedRunId={target?.runId}
          onEditorDirty={onDirty}
        />
      </TabsContent>
      <TabsContent value="runtime" tabIndex={undefined} className={tabPanelClass}>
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
  invoker, returnFocus, onOpenNotice, createRoom,
}: {
  target?: DocumentTarget;
  files: ChatMessageFile[];
  busy: boolean;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  invoker?: HTMLElement | null;
  returnFocus?: () => HTMLElement | null;
  createRoom: (title: string) => Promise<string>;
  onOpenNotice?: (target:AttentionItem)=>void;
}) {
  const ui = useWorkspaceText();
  const dirty = useFilePreviewStore((state) => state.workbenchDirty);
  const setDirty = useFilePreviewStore((state) => state.setWorkbenchDirty);
  const generation = useFilePreviewStore((state) => state.workbenchGeneration);
  useEffect(() => () => setDirty(false), [setDirty]);
  useEffect(() => {
    if (!dirty) return;
    const stop = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", stop);
    return () => window.removeEventListener("beforeunload", stop);
  }, [dirty]);
  function close() {
    if (!dirty) {
      onOpenChange(false);
      return;
    }
    useFilePreviewStore.getState().guard(() => {
      onOpenChange(false);
      requestAnimationFrame(() => returnPanelFocus(invoker, returnFocus));
    }, undefined, "workbench");
    return false;
  }
  const currentConversationId = useConversationStore((state) => state.currentConversationId);
  const create = useMutation({
    mutationFn: () => createRoom(ui("문서 작업")),
    onSuccess: () => requestAnimationFrame(() =>
      document.querySelector<HTMLElement>('#workspace-document [role="tab"][aria-selected="true"]')?.focus()),
  });
  if (!open) return null;
  return (
    <NoticeNavigation.Provider value={dirty ? undefined : onOpenNotice}>
      <ChatDetailPanel pane="document" panelId="workspace-document" title={ui("문서 작업")} closeLabel={ui("닫기")} invoker={invoker}
        returnFocus={returnFocus} onClose={close}>
        {currentConversationId ? (
          <RoomContent key={[currentConversationId, target?.runId, target?.source?.id, generation].join(":")}
            roomId={currentConversationId} files={files} dirty={dirty} onDirty={setDirty}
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
      </ChatDetailPanel>
    </NoticeNavigation.Provider>
  );
}
