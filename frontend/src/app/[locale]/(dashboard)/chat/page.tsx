"use client";

import { ChatContainer, ConversationSidebar } from "@/components/chat";

import styles from "@/components/chat/conversation-layout.module.css";

export default function ChatPage() {
  // The ?id= query param is read by useConversations.fetchConversations on mount;
  // it sets currentConversationId AND loads messages atomically. Pre-setting the
  // id here would short-circuit that loader and leave the chat empty on refresh.
  return (
    <div
      className={`${styles.layout} -mx-3 -mt-4 -mb-4 flex min-h-0 flex-1 sm:-mx-6 sm:-mt-8 lg:-mb-8`}
    >
      <ChatContainer sidebar={<ConversationSidebar />} />
    </div>
  );
}
