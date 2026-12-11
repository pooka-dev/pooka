import { apiClient } from "@/lib/api-client";

export interface ArtifactVersionInfo {
  version: number;
  origin: "assistant" | "user_edit" | string;
  size_bytes: number;
  evicted: boolean;
  created_at: string;
}

export interface ArtifactInfo {
  id: string;
  title: string;
  kind: string;
  current_version: number;
  export_formats: string[];
  updated_at: string;
  versions: ArtifactVersionInfo[];
}

export interface ArtifactContent {
  artifact_id: string;
  title: string;
  kind: string;
  version: number;
  origin: string;
  evicted: boolean;
  too_large: boolean;
  content: string | null;
}

export interface ArtifactDiff {
  artifact_id: string;
  from_version: number;
  to_version: number;
  lines: string[];
}

export interface ArtifactExportResult {
  filename: string;
  path: string;
  folder: string;
}

export function fetchRoomArtifacts(room: string, signal?: AbortSignal) {
  return apiClient.get<{ items: ArtifactInfo[] }>(
    `/workbench/conversations/${encodeURIComponent(room)}/artifacts`,
    { signal },
  );
}

export function fetchArtifactVersion(
  room: string,
  artifactId: string,
  version: number,
  signal?: AbortSignal,
) {
  return apiClient.get<ArtifactContent>(
    `/workbench/conversations/${encodeURIComponent(room)}/artifacts/${encodeURIComponent(artifactId)}/versions/${version}`,
    { signal },
  );
}

export function fetchArtifactDiff(
  room: string,
  artifactId: string,
  fromVer: number,
  toVer: number,
  signal?: AbortSignal,
) {
  return apiClient.get<ArtifactDiff>(
    `/workbench/conversations/${encodeURIComponent(room)}/artifacts/${encodeURIComponent(artifactId)}/diff?from=${fromVer}&to=${toVer}`,
    { signal },
  );
}

export function saveArtifactEdit(room: string, artifactId: string, content: string) {
  return apiClient.post<ArtifactInfo>(
    `/workbench/conversations/${encodeURIComponent(room)}/artifacts/${encodeURIComponent(artifactId)}/edits`,
    { content },
  );
}

export function exportArtifact(
  room: string,
  artifactId: string,
  body: { version?: number; format?: string; rendered_html?: string } = {},
) {
  return apiClient.post<ArtifactExportResult>(
    `/workbench/conversations/${encodeURIComponent(room)}/artifacts/${encodeURIComponent(artifactId)}/export`,
    body,
  );
}
