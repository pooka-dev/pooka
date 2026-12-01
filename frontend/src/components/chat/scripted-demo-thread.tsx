"use client";

import { useEffect, useRef, type ReactNode } from "react";
import { A2uiHostProvider } from "@/components/a2ui";
import { QuestionPrompt } from "@/components/ui";
import { useChat, useConversations, useSlashCommands } from "@/hooks";
import { conversationMessagesToChatMessages } from "@/lib/conversation-to-chat";
import { useChatStore } from "@/stores";
import { ChatInput } from "./chat-input";
import styles from "./conversation-layout.module.css";
import { MessageList } from "./message-list";
import { PendingMessages } from "./pending-messages";
import { ToolApprovalDialog } from "./tool-approval-dialog";
import { WorkspaceChatSlot } from "@/components/layout/workspace-grid";

// Isolated from the ordinary CLI chat. The backend also requires the local scripted model.
export function ScriptedDemoThread({ children }: { children: ReactNode }) {
  const { currentConversationId, currentMessages, isLoading, fetchConversations } =
    useConversations();
  const addMessage = useChatStore((state) => state.addMessage);
  const chat = useChat({
    conversationId: currentConversationId,
    onConversationCreated: fetchConversations,
  });
  const { clearMessages, clearQueued, messages, sendMessage } = chat;
  const previousRoom = useRef(currentConversationId);
  const viewport = useRef<HTMLDivElement>(null);
  const followsLatest = useRef(true);
  const { commands } = useSlashCommands();

  useEffect(() => {
    if (previousRoom.current !== currentConversationId) {
      if (previousRoom.current !== null) {
        clearMessages();
        clearQueued();
      }
      previousRoom.current = currentConversationId;
      followsLatest.current = true;
    }
    if (!currentMessages.length) return;
    clearMessages();
    for (const message of conversationMessagesToChatMessages(currentMessages)) addMessage(message);
  }, [addMessage, clearMessages, clearQueued, currentConversationId, currentMessages]);

  useEffect(() => {
    const box = viewport.current;
    if (box && followsLatest.current) box.scrollTop = box.scrollHeight;
  }, [messages]);

  function regenerate(messageId: string) {
    const index = messages.findIndex((message) => message.id === messageId);
    const prompt = messages
      .slice(0, Math.max(0, index))
      .findLast((message) => message.role === "user");
    if (prompt) sendMessage(prompt.content, prompt.fileIds, prompt.files);
  }

  return (
    <A2uiHostProvider
      value={{
        conversationId: currentConversationId,
        officeInPanel: true,
        onAction: chat.sendUiAction,
        busy: chat.isProcessing || !chat.isConnected,
      }}
    >
      <div
        ref={viewport}
        data-workspace-messages
        className={`${styles.scrollGutter} min-h-0 flex-1 overflow-y-auto py-4`}
        onScroll={(event) => {
          const box = event.currentTarget;
          followsLatest.current = box.scrollHeight - box.scrollTop - box.clientHeight <= 150;
        }}
      >
        <div className={styles.readingColumn}>
          {messages.length ? (
            <MessageList messages={messages} onRegenerate={regenerate} />
          ) : (
            children
          )}
          {isLoading && !messages.length && currentConversationId && (
            <p role="status">대화 기록을 불러오는 중…</p>
          )}
        </div>
      </div>
      <WorkspaceChatSlot />
      <footer data-workspace-footer="chat"
        className={`${styles.chatFooter} max-h-[65%] shrink-0 overflow-y-auto overscroll-contain`}>
      <div className={`${styles.readingColumn} space-y-2 py-2`}>
        {chat.pendingApproval && (
          <ToolApprovalDialog
            actionRequests={chat.pendingApproval.actionRequests}
            reviewConfigs={chat.pendingApproval.reviewConfigs}
            onDecisions={chat.sendResumeDecisions}
            disabled={!chat.isConnected}
          />
        )}
        {!!chat.pendingQuestions?.length && (
          <QuestionPrompt
            questions={chat.pendingQuestions}
            onComplete={chat.sendAskUserResponses}
            disabled={!chat.isConnected}
          />
        )}
        {!!chat.queuedMessages.length && (
          <PendingMessages messages={chat.queuedMessages} onCancel={chat.cancelQueued} />
        )}
        <div className="bg-card rounded-lg border p-2">
          <ChatInput
            onSend={sendMessage}
            disabled={
              !chat.isConnected || !!chat.pendingApproval || !!chat.pendingQuestions?.length
            }
            isProcessing={chat.isProcessing}
            onStop={chat.stopGeneration}
            commands={commands.filter((command) => command.name !== "settings")}
            slashContext={{
              clearChat: clearMessages,
              regenerateLast: () => {
                const last = messages.findLast((message) => message.role === "assistant");
                if (last) regenerate(last.id);
              },
              openSettings: () => {},
            }}
          />
        </div>
        <p role="status" className="text-meta text-muted-foreground">
          {chat.isConnected ? "Local demo connected" : "Local demo offline"}
        </p>
      </div>
      </footer>
    </A2uiHostProvider>
  );
}
