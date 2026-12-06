"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";
import { readTokenUsage } from "@/api/token-usage";
import { useAuthStore } from "@/stores";

const tokenUsageKey = (userId: string | undefined, room?: string | null) =>
  ["token-usage", userId, room ?? "all"] as const;

/** API key runner token totals across the user's rooms, or in one room when `room` is given. */
export function useTokenUsage(room?: string | null) {
  const userId = useAuthStore((state) => state.user?.id);
  return useQuery({
    queryKey: tokenUsageKey(userId, room),
    queryFn: ({ signal }) => readTokenUsage(room, signal),
    staleTime: 30_000,
    retry: false,
  });
}

/** Reread every token total after a reply was saved with its usage. */
export function useRefreshTokenUsage() {
  const userId = useAuthStore((state) => state.user?.id);
  const client = useQueryClient();
  return useCallback(
    () => client.invalidateQueries({ queryKey: ["token-usage", userId] }),
    [client, userId],
  );
}
