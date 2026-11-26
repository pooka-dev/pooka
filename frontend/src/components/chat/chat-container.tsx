"use client";

import { useCallback, useLayoutEffect, useMemo, useRef, useState } from "react";
import dynamic from "next/dynamic";
import { PanelLeft } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useConversations } from "@/hooks";
import { conversationMessagesToChatMessages } from "@/lib/conversation-to-chat";
import { useChatSidebarStore, useConversationStore, useFilePreviewStore } from "@/stores";
import { useSourcesPanelStore } from "@/stores/sources-panel-store";
import { A2uiHostProvider } from "@/components/a2ui";
import { CliThread } from "@/components/workbench/cli-thread";
import { SessionDockContext, useDetailWidth } from "@/components/workbench/session-dock";
import { FilePreviewPanel } from "./file-preview-panel";
import { MessageList } from "./message-list";
import { SourcesPanel } from "./sources-panel";

const RoomWorkbench = dynamic(() =>
  import("@/components/workbench/room-workbench").then((mod) => mod.RoomWorkbench),
);

export function ChatContainer() {
  const {
    currentConversationId,
    currentMessages,
    isLoading,
    conversations,
    createConversation,
    selectConversation,
  } = useConversations();
  // Keep the new thread mounted while its first turn acquires a permanent room ID.
  const draft = useRef({ generation: 0, adoptedRoom: "" });
  const key =
    currentConversationId === null
      ? "draft-" + draft.current.generation
      : currentConversationId === draft.current.adoptedRoom
        ? "draft-" + (draft.current.generation - 1)
        : currentConversationId;

  const openRoomList = useChatSidebarStore((state) => state.open);
  const detailOpen = useFilePreviewStore((state) => !!state.file);
  const sourcesOpen = useSourcesPanelStore((state) => state.isOpen);
  useLayoutEffect(() => {
    useFilePreviewStore.getState().close();
    useSourcesPanelStore.getState().close();
  }, [key]);

  const createRoom = useCallback(
    async (prompt: string, signal?: AbortSignal | null) => {
      signal?.throwIfAborted();
      if (useConversationStore.getState().currentConversationId) {
        throw new Error("채팅방이 바뀌었습니다. 현재 방에서 다시 보내 주세요.");
      }
      const room = await createConversation(prompt.slice(0, 60));
      if (!room) throw new Error("새 채팅방을 만들지 못했습니다.");
      signal?.throwIfAborted();
      if (useConversationStore.getState().currentConversationId) {
        throw new Error("채팅방이 바뀌었습니다. 현재 방에서 다시 보내 주세요.");
      }
      draft.current = { generation: draft.current.generation + 1, adoptedRoom: room.id };
      void selectConversation(room.id);
      return room.id;
    },
    [createConversation, selectConversation],
  );

  const saved = useMemo(
    () =>
      conversationMessagesToChatMessages(
        currentMessages.filter((m) => m.conversation_id === currentConversationId),
      ),
    [currentMessages, currentConversationId],
  );
  const title = conversations.find((c) => c.id === currentConversationId)?.title;
  // The CLI session view docks here when the chat and the panel both fit.
  const row = useRef<HTMLDivElement>(null);
  const { width, wide } = useDetailWidth(row);
  const [dock, setDock] = useState<HTMLDivElement | null>(null);
  const dockValue = useMemo(
    () => ({ node: dock, wide, availableWidth: width }),
    [dock, wide, width],
  );
  return (
    <A2uiHostProvider value={{ conversationId: currentConversationId }}>
      <SessionDockContext.Provider value={dockValue}>
        <div ref={row} className="flex h-full min-h-0">
          <section
            aria-label="에이전트 대화"
            className="mx-auto flex min-h-0 max-w-5xl min-w-0 flex-1 flex-col"
          >
            <header className="min-h-bar flex shrink-0 items-center justify-between gap-2 border-b px-4 py-1">
              <div className="flex min-w-0 items-center gap-2">
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-sm"
                  className="shrink-0 md:hidden"
                  aria-label="채팅방 목록 열기"
                  aria-haspopup="dialog"
                  onClick={openRoomList}
                >
                  <PanelLeft aria-hidden="true" />
                </Button>
                <h1
                  data-chat-room-heading
                  tabIndex={-1}
                  className="text-title min-w-0 truncate"
                  title={title}
                >
                  {title || (currentConversationId ? "대화" : "새 대화")}
                </h1>
              </div>
              <RoomWorkbench busy={isLoading} files={saved.flatMap((m) => m.files ?? [])} />
            </header>
            <CliThread
              key={key}
              initialRoom={currentConversationId}
              createRoom={createRoom}
              roomTitle={title || (currentConversationId ? "대화" : "새 대화")}
              detailOpen={detailOpen || sourcesOpen}
            >
              {saved.length > 0 && <MessageList messages={saved} />}
            </CliThread>
          </section>
          <div ref={setDock} className="contents" />
          <FilePreviewPanel />
          <SourcesPanel />
        </div>
      </SessionDockContext.Provider>
    </A2uiHostProvider>
  );
}
