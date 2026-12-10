import { apiClient } from "@/lib/api-client";

export type DocumentToolId = "officecli" | "kordoc" | "archify";
export type DocumentToolState = "ready" | "disabled" | "missing";

export interface DocumentTool {
  id: DocumentToolId;
  label: string;
  state: DocumentToolState;
  enabled: boolean;
  installed: boolean;
  version: string | null;
  setting: string;
  install_target: string;
}

export interface DocumentToolList {
  items: DocumentTool[];
  total: number;
}

export function readDocumentTools(signal?: AbortSignal) {
  return apiClient.get<DocumentToolList>("/workbench/runtime/document-tools", { signal });
}
