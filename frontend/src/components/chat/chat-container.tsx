"use client";

import { useCallback, useMemo, useRef, useState } from "react";
import dynamic from "next/dynamic";
import { useConversations } from "@/hooks";
import { conversationMessagesToChatMessages } from "@/lib/conversation-to-chat";
import { useConversationStore } from "@/stores";
import { A2uiHostProvider } from "@/components/a2ui";
import { CliThread } from "@/components/workbench/cli-thread";
import { SessionDockContext, useWideEnough } from "@/components/workbench/session-dock";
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
  const wide = useWideEnough(row);
  const [dock, setDock] = useState<HTMLDivElement | null>(null);
  const dockValue = useMemo(() => ({ node: dock, wide }), [dock, wide]);
  return (
    <A2uiHostProvider value={{ conversationId: currentConversationId }}>
      <SessionDockContext.Provider value={dockValue}>
        <div ref={row} className="flex h-full min-h-0">
          <section
            aria-label="에이전트 대화"
            className="mx-auto flex min-h-0 max-w-5xl min-w-0 flex-1 flex-col"
          >
            <header className="flex items-center justify-between gap-3 border-b px-4 py-2">
              <h1 className="truncate text-sm font-medium">
                {title || (currentConversationId ? "대화" : "새 대화")}
              </h1>
              <RoomWorkbench busy={isLoading} files={saved.flatMap((m) => m.files ?? [])} />
            </header>
            <CliThread
              key={key}
              initialRoom={currentConversationId}
              createRoom={createRoom}
              roomTitle={title || (currentConversationId ? "대화" : "새 대화")}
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
