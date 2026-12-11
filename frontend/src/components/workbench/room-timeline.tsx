"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { createContext, Fragment, useContext, useMemo, type ReactNode } from "react";
import { MessagePrimitive, ThreadPrimitive, useAuiState } from "@assistant-ui/react";
import { MarkdownContent } from "@/components/chat/markdown-content";
import { MessageList } from "@/components/chat/message-list";
import { PseudonymPreviewText, useRoomPseudonymMap } from "@/components/workbench/pseudonym-hover";
import type { PseudonymEntry } from "@/api/extensions";
import { SentAttachments, splitAttachments } from "./cli-attachments";
import { ReplyTokenUsage, useReplyUsage } from "./token-usage";
import type { ChatMessage } from "@/types";

const PseudonymContext = createContext<{ enabled: boolean; entries: PseudonymEntry[] }>({
  enabled: false,
  entries: [],
});

function AssistantText({ text }: { text: string }) {
  const { enabled, entries } = useContext(PseudonymContext);
  const hasMatches =
    enabled && entries.length > 0 && entries.some((entry) => entry.original && text.includes(entry.original));
  if (hasMatches) {
    return (
      <div className="space-y-1">
        <MarkdownContent content={text} />
        <div className="border-workspace-divider bg-muted/30 text-meta rounded-md border px-2 py-1">
          <PseudonymPreviewText text={text} entries={entries} enabled={enabled} />
        </div>
      </div>
    );
  }
  return <MarkdownContent content={text} />;
}

const markdownParts = { Text: AssistantText };

function UserText({ text }: { text: string }) {
  const { text: typed, files } = splitAttachments(text);
  return <>{typed}<SentAttachments files={files} /></>;
}
const userParts = { Text: UserText };

function CliMessageRow() {
  const ui = useWorkspaceText();
  const role = useAuiState((state) => state.message.role);
  const id = useAuiState((state) => state.message.id);
  const isLast = useAuiState((state) => state.message.isLast);
  const usage = useReplyUsage(id, isLast);
  return (
    <MessagePrimitive.Root
      className={
        role === "user"
          ? "bg-muted rounded-card ml-auto w-fit max-w-[86%] min-w-0 px-3 py-2"
          : "max-w-prose min-w-0 px-1 py-2"
      }
    >
      <span className="sr-only">{role === "user" ? ui("나") : ui("에이전트")}</span>
      <div className="text-chat-content wrap-anywhere whitespace-pre-wrap">
        <MessagePrimitive.Parts components={role === "assistant" ? markdownParts : userParts} />
      </div>
      {role === "assistant" && usage && <ReplyTokenUsage usage={usage} />}
    </MessagePrimitive.Root>
  );
}

const cliComponents = { Message: CliMessageRow };

type Row = { key: string; time: number } & (
  | { kind: "cli"; index: number }
  | { kind: "saved"; message: ChatMessage }
);

/** Only CLI turns belong to the agent runtime. Merge the two sources at display time. */
export function RoomTimeline({
  room,
  saved,
  historyTimes,
  activity,
}: {
  room?: string | null;
  saved: ChatMessage[];
  historyTimes: ReadonlyMap<string, number | null>;
  /** The current run's card, placed where its reply starts (or last while no reply exists yet). */
  activity?: ReactNode;
}) {
  const messages = useAuiState((state) => state.thread.messages);
  const pseudonymMap = useRoomPseudonymMap(room ?? null);
  const pseudoCtx = useMemo(
    () => ({
      enabled: Boolean(pseudonymMap.data?.enabled),
      entries: pseudonymMap.data?.entries ?? [],
    }),
    [pseudonymMap.data],
  );
  const rows = useMemo(() => {
    let turnStart = Number.NEGATIVE_INFINITY;
    const ordered: Row[] = messages.map((message, index) => {
      if (historyTimes.has(message.id)) {
        // Legacy CLI turns have no clock. Keep their transcript order ahead of dated events.
        turnStart = historyTimes.get(message.id) ?? Number.NEGATIVE_INFINITY;
      } else if (message.role === "user" || index === 0) {
        turnStart = message.createdAt.getTime();
      }
      return { kind: "cli", key: "cli-" + message.id, index, time: turnStart };
    });
    for (const message of saved) {
      ordered.push({ kind: "saved", key: "room-" + message.id, time: message.timestamp.getTime(), message });
    }
    return ordered.sort((left, right) => left.time - right.time);
  }, [messages, saved, historyTimes]);

  const lastUser = messages.findLastIndex((message) => message.role === "user");
  const reply = lastUser >= 0 && messages[lastUser + 1]?.role === "assistant" ? lastUser + 1 : -1;
  const items: ReactNode[] = rows.map((row) =>
    row.kind === "cli" ? (
      <ThreadPrimitive.MessageByIndex key={row.key} index={row.index} components={cliComponents} />
    ) : (
      <MessageList key={row.key} messages={[row.message]} />
    ),
  );
  if (activity) {
    // One keyed sibling: the reply is inserted after the card, so the card keeps its node and focus.
    const at = rows.findIndex((row) => row.kind === "cli" && row.index === reply);
    items.splice(at >= 0 ? at : items.length, 0, <Fragment key="run-activity">{activity}</Fragment>);
  }
  return <PseudonymContext.Provider value={pseudoCtx}>{items}</PseudonymContext.Provider>;
}
