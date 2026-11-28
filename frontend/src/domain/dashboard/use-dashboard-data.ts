"use client";

import { useQuery } from "@tanstack/react-query";
import { listConversations } from "@/api/conversations";
import { getHealth } from "@/api/health";
import { qk } from "@/lib/query-keys";

export function useDashboardData() {
  const health = useQuery({
    queryKey: qk.health(),
    queryFn: getHealth,
    staleTime: 60_000,
  });
  const conversations = useQuery({
    queryKey: qk.conversations.count(),
    queryFn: async () => {
      const response = await listConversations(1);
      return response.total ?? response.items?.length ?? 0;
    },
  });

  return { health, conversations };
}
