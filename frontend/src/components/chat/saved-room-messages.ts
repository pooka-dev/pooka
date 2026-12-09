"use client";

import { useEffect, useMemo, useState } from "react";
import { roomPath, useWorkbenchData } from "@/components/workbench/shared";
import { conversationMessagesToChatMessages } from "@/lib/conversation-to-chat";
import { useAuthStore } from "@/stores";
import type { ConversationMessage } from "@/types";

const noPosts: ConversationMessage[] = [];

export function useSavedRoomMessages(room: string | null, history: ConversationMessage[]) {
  const user = useAuthStore((state) => state.user?.id);
  const posts = useWorkbenchData<ConversationMessage[]>(
    room ? roomPath(room) + "/monitors/posts" : "",
    5000,
    !!room,
  );
  // The endpoint returns a sliding window. Keep posts already displayed until leaving this room.
  const [received, setReceived] = useState({ user, room, rows: noPosts });
  useEffect(() => {
    setReceived((prior) => {
      const sameRoom = prior.room === room && prior.user === user;
      const rows = sameRoom ? prior.rows : noPosts;
      const seen = new Set(rows.map((post) => post.id));
      const added = (posts.data ?? []).filter(
        (post) =>
          post.conversation_id === room &&
          (post.model_name === "local-schedule" || post.model_name === "local-monitor") &&
          post.role === "assistant" &&
          !seen.has(post.id),
      );
      if (sameRoom && !added.length) return prior;
      return { user, room, rows: [...rows, ...added] };
    });
  }, [user, room, posts.data]);

  return useMemo(() => {
    if (!room) return [];
    const messages = new Map<string, ConversationMessage>();
    for (const message of history) {
      if (message.conversation_id === room) messages.set(message.id, message);
    }
    if (received.user === user && received.room === room) {
      for (const post of received.rows) {
        if (!messages.has(post.id)) messages.set(post.id, post);
      }
    }
    const ordered = [...messages.values()].sort(
      (a, b) => Date.parse(a.created_at) - Date.parse(b.created_at),
    );
    return conversationMessagesToChatMessages(ordered);
  }, [history, received, user, room]);
}
