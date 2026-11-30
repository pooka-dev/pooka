import { ChatContainer } from "@/components/chat";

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
      className={`${styles.layout} flex min-h-0 flex-1`}
    >
      <ChatContainer scriptedDemo={scriptedDemo} />
    </div>
  );
}
