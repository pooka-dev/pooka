import { ChatContainer, ConversationSidebar } from "@/components/chat";

import styles from "@/components/chat/conversation-layout.module.css";

export default async function ChatPage({
  searchParams,
}: {
  searchParams: Promise<{ demo?: string | string[] }>;
}) {
  const { demo } = await searchParams;
  const scriptedDemo = process.env.POOKA_SMOKE_DEMO === "1" && demo === "1";
  // The ?id= query param is read by useConversations.fetchConversations on mount;
  // it sets currentConversationId AND loads messages atomically. Pre-setting the
  // id here would short-circuit that loader and leave the chat empty on refresh.
  return (
    <div
      className={`${styles.layout} -mx-3 -mt-4 -mb-4 flex min-h-0 flex-1 sm:-mx-6 sm:-mt-8 lg:-mb-8`}
    >
      <ChatContainer sidebar={<ConversationSidebar />} scriptedDemo={scriptedDemo} />
    </div>
  );
}
