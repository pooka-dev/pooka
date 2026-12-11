import { apiClient } from "@/lib/api-client";

export interface DefaultWorkspaceInfo {
  path: string;
  is_custom: boolean;
  accessible: boolean;
  cloud_sync_warning: boolean;
  files_limit_bytes: number;
  allowed_limits: number[];
  files_bytes: number;
  downloads_bytes: number;
  protected_over_limit: boolean;
}

export interface RecentWorkspaceItem {
  path: string;
  name: string;
  chat_count: number;
  is_default: boolean;
}

export interface WorkspaceFileEntry {
  name: string;
  /** Folder under the section ("" at its top level). */
  dir?: string;
  size: number;
  modified_at: string;
  /** For a backup: the workspace-relative path it was taken from, when recorded. */
  original?: string | null;
}

export interface ChatWorkspaceInfo {
  room_id: string;
  path: string;
  name: string;
  is_custom: boolean;
  is_shared: boolean;
  shared_chat_count: number;
  fell_back_to_default: boolean;
  cloud_sync_warning: boolean;
  files: WorkspaceFileEntry[];
  downloads: WorkspaceFileEntry[];
  backups: WorkspaceFileEntry[];
}

export interface ChatWorkspaceSwitchResult {
  workspace: ChatWorkspaceInfo;
  previous_path: string | null;
  previous_is_custom: boolean;
  was_shared: boolean;
}

export function fetchDefaultWorkspace(signal?: AbortSignal) {
  return apiClient.get<DefaultWorkspaceInfo>("/workbench/workspaces/default", { signal });
}

export function updateDefaultWorkspace(body: {
  path?: string;
  files_limit_bytes?: number;
  confirm_cloud_sync?: boolean;
}) {
  return apiClient.put<DefaultWorkspaceInfo>("/workbench/workspaces/default", body);
}

export function fetchRecentWorkspaces(signal?: AbortSignal) {
  return apiClient.get<{ items: RecentWorkspaceItem[] }>("/workbench/workspaces/recent", {
    signal,
  });
}

export function fetchChatWorkspace(room: string, signal?: AbortSignal) {
  return apiClient.get<ChatWorkspaceInfo>(
    `/workbench/conversations/${encodeURIComponent(room)}/chat-workspace`,
    { signal },
  );
}

export function switchChatWorkspace(
  room: string,
  body: { path?: string; use_default?: boolean; confirm_cloud_sync?: boolean },
) {
  return apiClient.put<ChatWorkspaceSwitchResult>(
    `/workbench/conversations/${encodeURIComponent(room)}/chat-workspace`,
    body,
  );
}

export function restoreWorkspaceBackup(room: string, backupName: string, targetPath: string) {
  return apiClient.post<{ restored: string }>(
    `/workbench/conversations/${encodeURIComponent(room)}/chat-workspace/backups/restore`,
    { backup_name: backupName, target_path: targetPath },
  );
}
