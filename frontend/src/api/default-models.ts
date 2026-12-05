import { apiClient } from "@/lib/api-client";

/** Save a chat runner's default model; null goes back to the automatic choice. */
export function saveDefaultModel(engine: string, model: string | null) {
  return apiClient.put<void>(`/workbench/runtime/default-models/${encodeURIComponent(engine)}`, { model });
}
