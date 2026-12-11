"use client";

import { Fragment, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { fetchRoomPseudonymMap, type PseudonymEntry } from "@/api/extensions";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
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

export interface PseudonymMatcher {
  pattern: RegExp;
  tokens: ReadonlyMap<string, string>;
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** Longest originals first, so a longer value is never split by a shorter one inside it. */
export function buildPseudonymMatcher(
  entries: readonly PseudonymEntry[],
  enabled: boolean,
): PseudonymMatcher | null {
  if (!enabled || !entries.length) return null;
  const sorted = entries
    .filter((entry) => entry.original.length > 0)
    .sort((a, b) => b.original.length - a.original.length);
  if (!sorted.length) return null;
  const tokens = new Map<string, string>();
  for (const item of sorted) {
    if (!tokens.has(item.original)) tokens.set(item.original, item.token);
  }
  return {
    pattern: new RegExp(`(${sorted.map((entry) => escapeRegExp(entry.original)).join("|")})`, "g"),
    tokens,
  };
}

/** An original value shown in place, with the pseudonym sent to the AI on hover or focus (PD-20). */
export function PseudonymToken({ original, token }: { original: string; token: string }) {
  const ui = useWorkspaceText();
  const label = ui("AI에게는 {0}로 보냈습니다", [token]);
  return (
    <TooltipProvider delayDuration={150}>
      <Tooltip>
        <TooltipTrigger asChild>
          <button
            type="button"
            aria-label={`${original} (${label})`}
            data-pseudonym-token={token}
            className="decoration-muted-foreground/60 font-[inherit] text-inherit focus-visible:outline-ring inline cursor-help border-0 bg-transparent p-0 underline decoration-dotted underline-offset-4 focus-visible:outline-2"
          >
            {original}
          </button>
        </TooltipTrigger>
        <TooltipContent side="top">{label}</TooltipContent>
      </Tooltip>
    </TooltipProvider>
  );
}

interface PseudonymPreviewTextProps {
  text: string;
  entries: readonly PseudonymEntry[];
  enabled: boolean;
}

/** Plain text with each restored original value marked as a PseudonymToken. */
export function PseudonymPreviewText({ text, entries, enabled }: PseudonymPreviewTextProps) {
  const segments = useMemo(() => {
    const matcher = buildPseudonymMatcher(entries, enabled);
    if (!matcher || !text) return null;
    const parts = text.split(matcher.pattern);
    if (parts.length <= 1) return null;
    return parts.map((part, index) => ({ key: index, part, token: matcher.tokens.get(part) ?? null }));
  }, [text, entries, enabled]);

  if (!segments) return <>{text}</>;

  return (
    <>
      {segments.map(({ key, part, token }) =>
        token ? <PseudonymToken key={key} original={part} token={token} /> : <Fragment key={key}>{part}</Fragment>,
      )}
    </>
  );
}
