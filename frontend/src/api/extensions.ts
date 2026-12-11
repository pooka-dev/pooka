import { apiClient } from "@/lib/api-client";
import type { PermissionLevel } from "@/lib/cli-chat-preferences";

export interface ExtensionSettings {
  default_permission_level: PermissionLevel;
  pseudonym_preview_enabled: boolean;
  default_workspace_path: string | null;
  files_limit_bytes: number;
  trusted_connectors: string[];
  disabled_extensions: string[];
  dismissed_discoveries: string[];
  /** Result of removing old-format chat folders after an update, until acknowledged (PD-42, PD-49). */
  workspace_notice?: { cleaned: number; failed: number } | null;
}

export interface ExtensionSettingsUpdate {
  default_permission_level?: PermissionLevel;
  pseudonym_preview_enabled?: boolean;
  default_workspace_path?: string | null;
  files_limit_bytes?: number;
  trusted_connectors?: string[];
  disabled_extensions?: string[];
  dismissed_discoveries?: string[];
  ack_workspace_notice?: boolean;
}

export interface PseudonymEntry {
  token: string;
  original: string;
  kind: string;
}

export interface RoomPseudonymMap {
  enabled: boolean;
  entries: PseudonymEntry[];
}

export interface ToolDecisionBody {
  request: string;
  allow: boolean;
  trust_connector?: boolean;
  stop?: boolean;
  reason?: string;
}

export function fetchExtensionSettings(signal?: AbortSignal) {
  return apiClient.get<ExtensionSettings>("/workbench/runtime/extension-settings", { signal });
}

export function updateExtensionSettings(body: ExtensionSettingsUpdate) {
  return apiClient.put<ExtensionSettings>("/workbench/runtime/extension-settings", body);
}

export function fetchRoomPseudonymMap(room: string, signal?: AbortSignal) {
  return apiClient.get<RoomPseudonymMap>(
    `/workbench/runtime/rooms/${encodeURIComponent(room)}/pseudonym-map`,
    { signal },
  );
}

export function sendToolDecision(room: string, run: string, body: ToolDecisionBody) {
  return apiClient.post<{ decided: boolean }>(
    `/workbench/runtime/rooms/${encodeURIComponent(room)}/cli-runs/${encodeURIComponent(run)}/tool-requests`,
    body,
  );
}
