import { apiClient } from "@/lib/api-client";
import type { ApiRunner } from "./api-keys";

/**
 * Tokens one API key runner turn used, as the provider reported them. `input_tokens` includes
 * cached input and `output_tokens` includes reasoning, so `total_tokens` is their sum.
 */
export interface TokenUsage {
  engine: ApiRunner;
  model: string;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  cache_read_tokens: number;
  cache_write_tokens: number;
}

export interface TokenUsageTotal {
  engine: ApiRunner;
  turns: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  cache_read_tokens: number;
  cache_write_tokens: number;
}

export interface TokenUsageList {
  items: TokenUsageTotal[];
  total: number;
}

/** Totals per API key runner across the user's saved rooms, or in one room. */
export function readTokenUsage(room?: string | null, signal?: AbortSignal) {
  const path = room
    ? `/workbench/runtime/rooms/${encodeURIComponent(room)}/token-usage`
    : "/workbench/runtime/token-usage";
  return apiClient.get<TokenUsageList>(path, { signal });
}

const counts = [
  "input_tokens",
  "output_tokens",
  "total_tokens",
  "cache_read_tokens",
  "cache_write_tokens",
] as const;

/** A reply's usage from the chat stream or transcript, or undefined when it is not well formed. */
export function parseTokenUsage(value: unknown): TokenUsage | undefined {
  if (!value || typeof value !== "object") return undefined;
  const item = value as Record<string, unknown>;
  if (typeof item.engine !== "string" || typeof item.model !== "string") return undefined;
  if (!counts.every((name) => Number.isSafeInteger(item[name]) && (item[name] as number) >= 0)) return undefined;
  return item as unknown as TokenUsage;
}
