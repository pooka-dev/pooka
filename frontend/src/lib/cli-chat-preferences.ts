import { apiClient } from "@/lib/api-client";

export type Effort = "none" | "minimal" | "low" | "medium" | "high" | "xhigh" | "max" | "ultra";
export const DEFAULT_CLI_MODEL_PREFERENCE = "default";

export type PermissionLevel = 1 | 2 | 3 | 4 | 5;

export interface CliChatPreference {
  engine: string;
  effort: Effort;
  model?: string | null;
  permission_level?: PermissionLevel | null;
}

const pendingSaves = new Map<string, Promise<unknown>>();

export function saveCliChatPreference(room: string, preference: CliChatPreference) {
  // Preserve the order of changes even when the room is closed and immediately reopened.
  const previous = pendingSaves.get(room) ?? Promise.resolve();
  const save = previous
    .catch(() => undefined)
    .then(() =>
      apiClient.put<CliChatPreference>(
        `/workbench/runtime/rooms/${room}/cli-preferences`,
        preference,
      ),
    );
  pendingSaves.set(room, save);
  const clear = () => {
    if (pendingSaves.get(room) === save) pendingSaves.delete(room);
  };
  void save.then(clear, clear);
  return save;
}

export async function readCliChat<T>(room: string, signal: AbortSignal) {
  await pendingSaves.get(room)?.catch(() => undefined);
  signal.throwIfAborted();
  return apiClient.get<T>(`/workbench/runtime/rooms/${room}/cli-chat`, { signal });
}
