"use client";

import { useState } from "react";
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
import { DocumentPanel } from "./document-panel";
import { CliThread } from "./cli-thread";
import { MonitorPanel } from "./monitor-panel";
import { RuntimePanel } from "./runtime-panel";
import { Notice, hintClass } from "./shared";

function RoomContent({ roomId, files }: { roomId: string; files: ChatMessageFile[] }) {
  const [tab, setTab] = useState("documents");
  const [snapshot, setSnapshot] = useState<{ id: string; filename: string }>();
  return (
    <Tabs value={tab} onValueChange={setTab} className="min-h-0 overflow-y-auto px-4 pb-5 sm:px-6">
      <TabsList aria-label="방 작업 메뉴" className="sticky top-0 z-10 my-2 w-full">
        <TabsTrigger value="documents" className="flex-1">
          문서
        </TabsTrigger>
        <TabsTrigger value="monitors" className="flex-1">
          웹 모니터링
        </TabsTrigger>
        <TabsTrigger value="cli" className="flex-1">
          CLI 채팅
        </TabsTrigger>
        <TabsTrigger value="runtime" className="flex-1">
          실행 환경
        </TabsTrigger>
      </TabsList>
      <TabsContent value="documents">
        <DocumentPanel roomId={roomId} files={files} snapshot={snapshot} />
      </TabsContent>
      <TabsContent value="monitors">
        <MonitorPanel
          roomId={roomId}
          onUseSource={(id, name) => {
            setSnapshot({ id, filename: name });
            setTab("documents");
          }}
        />
      </TabsContent>
      <TabsContent value="cli">
        <CliThread roomId={roomId} />
      </TabsContent>
      <TabsContent value="runtime">
        <RuntimePanel roomId={roomId} />
      </TabsContent>
    </Tabs>
  );
}

export function RoomWorkbench({
  files,
  busy,
  open,
  onOpenChange,
  onCloseAutoFocus,
}: {
  files: ChatMessageFile[];
  busy: boolean;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCloseAutoFocus: (event: Event) => void;
}) {
  const { currentConversationId, createConversation, selectConversation } = useConversations();
  const create = useMutation({
    mutationFn: async () => {
      const room = await createConversation("문서 작업");
      if (!room) throw new Error("채팅방을 만들지 못했습니다. 로그인 상태를 확인해 주세요.");
      await selectConversation(room.id);
    },
  });
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        onCloseAutoFocus={onCloseAutoFocus}
        className="right-0 left-auto h-dvh max-w-xl translate-x-0 grid-rows-[auto_minmax(0,1fr)] gap-1 overflow-hidden rounded-none p-0 sm:rounded-none"
      >
        <DialogHeader className="border-b px-4 py-5 text-left sm:px-6">
          <DialogTitle>방 작업</DialogTitle>
          <DialogDescription>
            문서 검토와 웹 실행 기록을 이 채팅방에서 관리합니다.
          </DialogDescription>
        </DialogHeader>
        {currentConversationId ? (
          <RoomContent key={currentConversationId} roomId={currentConversationId} files={files} />
        ) : (
          <div className="space-y-4 p-6">
            <p className={hintClass}>
              작업을 저장할 채팅방을 만드세요. 기존 방은 대화 목록에서 열 수 있습니다.
            </p>
            <Button onClick={() => create.mutate()} disabled={busy || create.isPending}>
              작업용 채팅방 만들기
            </Button>
            <Notice error={create.error} />
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
