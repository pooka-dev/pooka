import { apiClient } from "@/lib/api-client";
import type { DocumentRun, Scalar } from "@/types/document-work";

export type EditorValue = { sheet: string; cell: string; value: Scalar };
export type EditorCell = {
  row: number;
  column: number;
  address: string;
  editable: boolean;
  formula: string | null;
  value: Scalar;
};
export type EditorSheet = { name: string; cells: EditorCell[]; merges: string[] };
export type EditorView = {
  filename: string;
  version: string;
  edit_id: string | null;
  edits: EditorValue[];
  sheets: EditorSheet[];
};

function path(room: string, workbook: string) {
  return `/workbench/conversations/${room}/documents/workbooks/${workbook}`;
}
export const readEditor = (room: string, workbook: string, signal: AbortSignal) =>
  apiClient.get<EditorView>(path(room, workbook), { signal, cache: "no-store" });

export function saveEditor(
  room: string,
  workbook: string,
  input: { base_version_id: string; expected_edit_id: string | null; changes: EditorValue[] },
) {
  return apiClient.post<DocumentRun>(path(room, workbook) + "/edits", input);
}

export function discardEditor(room: string, workbook: string, version: string, revision: string) {
  return apiClient.delete<void>(path(room, workbook) + "/edits/" + revision, {
    params: { base_version_id: version },
  });
}

export const draftDownload = (room: string, draft: string) =>
  `/api/workbench/conversations/${room}/documents/runs/${draft}/draft-file`;

export const hancomPage = (room: string, document: string, page: number) =>
  `/api/workbench/conversations/${room}/documents/hancom/${document}/page/${page}`;

export async function importWorkspaceWorkbook(room: string, filename: string) {
  const { id } = await apiClient.post<{ id: string }>(
    "/workbench/conversations/" + room + "/documents/workspace-workbook",
    { filename },
  );
  return id;
}
