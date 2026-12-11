import { apiClient } from "@/lib/api-client";

export type UsageEngine = "claude" | "codex" | "agy";

export interface UsageWindow {
  id: string;
  label: string;
  used_percent: number;
  /** ISO time when the CLI reports one; otherwise `resets_text` carries the CLI's own wording. */
  resets_at: string | null;
  resets_text: string | null;
}

export interface RunnerUsage {
  engine: UsageEngine;
  available: boolean;
  windows: UsageWindow[];
  checked_at: string;
  detail: string | null;
}

export function readRunnerUsage(engine: UsageEngine, refresh = false, signal?: AbortSignal) {
  return apiClient.get<RunnerUsage>(`/workbench/runtime/runner-usage/${engine}`, {
    params: refresh ? { refresh: "true" } : undefined,
    signal,
  });
}
