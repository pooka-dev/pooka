import { apiClient } from "@/lib/api-client";
import type { ConversationListResponse } from "@/types/conversation";

export function listConversations(limit: number) {
  return apiClient.get<ConversationListResponse>("/conversations", {
    params: { limit: String(limit) },
  });
}
