"use client";

import { Fragment, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { fetchRoomPseudonymMap, type PseudonymEntry } from "@/api/extensions";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { useAuthStore } from "@/stores";

export function useRoomPseudonymMap(room: string | null) {
  const userId = useAuthStore((state) => state.user?.id);
  return useQuery({
    queryKey: ["workbench", userId, "pseudonym-map", room],
    enabled: Boolean(room),
    queryFn: ({ signal }) => fetchRoomPseudonymMap(room!, signal),
    staleTime: 10_000,
    retry: false,
  });
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

interface PseudonymPreviewTextProps {
  text: string;
  entries: readonly PseudonymEntry[];
  enabled: boolean;
}

/**
 * Highlights restored original values with a subtle dotted underline and reveals the exact
 * pseudonym token sent to the AI on hover/focus (PD-20). Renders plain text when disabled or empty.
 */
export function PseudonymPreviewText({ text, entries, enabled }: PseudonymPreviewTextProps) {
  const ui = useWorkspaceText();

  const segments = useMemo(() => {
    if (!enabled || !entries.length || !text) return null;
    const sorted = [...entries]
      .filter((e) => e.original.length > 0)
      .sort((a, b) => b.original.length - a.original.length);
    if (!sorted.length) return null;
    const map = new Map<string, string>();
    for (const item of sorted) {
      if (!map.has(item.original)) map.set(item.original, item.token);
    }
    const pattern = new RegExp(`(${sorted.map((e) => escapeRegExp(e.original)).join("|")})`, "g");
    const parts = text.split(pattern);
    if (parts.length <= 1) return null;
    return parts.map((part, index) => ({
      key: index,
      part,
      token: map.get(part) ?? null,
    }));
  }, [text, entries, enabled]);

  if (!segments) return <>{text}</>;

  return (
    <>
      {segments.map(({ key, part, token }) =>
        token ? (
          <button
            key={key}
            type="button"
            title={ui("AI에게는 {0}로 보냈습니다", [token])}
            aria-label={`${part} (${ui("AI에게는 {0}로 보냈습니다", [token])})`}
            className="decoration-muted-foreground/60 inline cursor-help border-0 bg-transparent p-0 font-inherit text-inherit underline decoration-dotted underline-offset-4 focus-visible:outline-ring focus-visible:outline-2"
          >
            {part}
          </button>
        ) : (
          <Fragment key={key}>{part}</Fragment>
        ),
      )}
    </>
  );
}
