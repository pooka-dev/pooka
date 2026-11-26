"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { apiClient } from "@/lib/api-client";
import { getErrorMessage } from "@/lib/utils";
import { useAuthStore } from "@/stores";

export function useWorkbenchData<T>(
  path: string,
  poll: number | false | ((data: T | undefined) => number | false) = false,
  enabled = true,
) {
  const userId = useAuthStore((state) => state.user?.id);
  return useQuery({
    queryKey: ["workbench", userId, path],
    enabled,
    queryFn: ({ signal }) => apiClient.get<T>("/workbench/" + path, { signal }),
    staleTime: 0,
    gcTime: 0,
    refetchOnWindowFocus: true,
    refetchInterval: typeof poll === "function" ? (q) => poll(q.state.data) : poll,
    retry: false,
  });
}

export function useWorkbenchAction(after: () => void | Promise<unknown>) {
  return useMutation({
    mutationFn: (operation: () => Promise<unknown>) => operation(),
    onSuccess: () => after(),
    retry: false,
  });
}

export function Notice({ error }: { error?: unknown }) {
  return error ? (
    <p
      role="alert"
      className="border-destructive/40 text-destructive rounded-md border p-3 text-sm"
    >
      {getErrorMessage(error)}
    </p>
  ) : null;
}

export const selectClass =
  "min-h-control w-full min-w-0 rounded-md border border-input bg-card px-2 py-1 text-sm";
export const fieldClass = "grid min-w-0 gap-1.5 text-sm font-medium";
export const sectionClass = "space-y-3 rounded-card border bg-card p-4";
export const hintClass = "text-sm leading-relaxed text-muted-foreground";

export interface RuntimeInfo {
  id: string;
  label: string;
  installed: boolean;
  auth: "unknown" | "not_required" | "not_configured" | "configured";
  protected: boolean;
  available: boolean;
  location: "local" | "external";
  install_url: string | null;
  detail: string;
  model: string | null;
}
export type TaskType = "document" | "web" | "chat";
export interface Doctor {
  runtimes: RuntimeInfo[];
  priorities: Record<TaskType, string[]>;
}

export function orderedRuntimes(doctor: Doctor | undefined, task: TaskType) {
  if (!doctor) return [];
  const order = doctor.priorities[task];
  const rank = (id: string) => {
    const i = order.indexOf(id);
    return i < 0 ? order.length : i;
  };
  return [...doctor.runtimes].sort((a, b) => rank(a.id) - rank(b.id));
}

export type Scalar = string | number | boolean | null;
export function showValue(value: Scalar) {
  if (value === null) return "빈 셀";
  if (typeof value === "string") return JSON.stringify(value);
  return String(value);
}

// Mirrors `Grounding` and `GroundingIssue` in backend/pipeline/contracts/documents.py.
export type Grounding =
  "verified" | "unverified_row" | "unverified_column" | "unbound" | "unsupported";
export type GroundingIssue =
  | "ROW_KEY_EMPTY"
  | "ROW_KEY_NOT_APPROVED"
  | "ROW_KEY_NO_COLUMN"
  | "ROW_KEY_STALE_BINDING"
  | "ROW_KEY_AMBIGUOUS_COLUMN"
  | "ROW_KEY_AMBIGUOUS_RECORD"
  | "ROW_KEY_MISMATCH"
  | "COLUMN_HEADER_MISSING"
  | "COLUMN_HEADER_MISMATCH"
  | "COLUMN_HEADER_AMBIGUOUS"
  | "COLUMN_LAYOUT_UNCLEAR";

export interface DocumentRun {
  id: string;
  status:
    "READY" | "FAILED" | "EXECUTING" | "REVIEW_REQUIRED" | "DRAFT_READY" | "APPROVED" | "REJECTED";
  base_version_id: string;
  base_sha256: string;
  workbook_id: string;
  source_id: string;
  targets: { target_ref: string; sheet: string; cell: string; expected_value: Scalar }[];
  evidence: { evidence_ref: string; text: string; location: string }[];
  a2ui?: import("@/lib/a2ui-protocol").A2uiWireMessage[];
  diagnostics: string[];
  changes: {
    basis?: "derived" | "direct";
    origin?: "user" | "model" | null;
    target_ref: string;
    value: Scalar;
    evidence_refs: string[];
    row_key?: string | null;
    grounding?: Grounding | null;
    grounding_issues?: GroundingIssue[];
  }[];
  draft_file_id: string | null;
  is_current: boolean;
  workbook_filename: string;
  source_filename: string;
  created_at: string;
}

export function roomPath(roomId: string) {
  return "conversations/" + encodeURIComponent(roomId);
}

export function safeLink(value: string | null) {
  if (!value) return undefined;
  try {
    const url = new URL(value);
    if (url.protocol === "https:" || url.protocol === "http:") return url.href;
  } catch {
    /* Malformed URLs are displayed as text. */
  }
}
