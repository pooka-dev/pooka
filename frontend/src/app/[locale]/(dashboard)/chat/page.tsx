import { ChatContainer, ConversationSidebar } from "@/components/chat";

import styles from "@/components/chat/conversation-layout.module.css";

export default async function ChatPage({
  searchParams,
}: {
  searchParams: Promise<{ demo?: string | string[] }>;
}) {
  const { demo } = await searchParams;
  const scriptedDemo = process.env.POOKA_SMOKE_DEMO === "1" && demo === "1";
  // Let the conversation hook set the deep-linked room and load its messages together.
  return (
    <div
      className={`${styles.layout} -mx-3 -mt-4 -mb-4 flex min-h-0 flex-1 sm:-mx-6 sm:-mt-8 lg:-mb-8`}
    >
      <ChatContainer sidebar={<ConversationSidebar />} scriptedDemo={scriptedDemo} />
    </div>
  );
}
