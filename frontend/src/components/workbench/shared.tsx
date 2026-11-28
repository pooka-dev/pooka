"use client";

import type { ReactNode } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { apiClient } from "@/lib/api-client";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { badgeVariants } from "@/components/ui/badge";
import { cn, getErrorMessage } from "@/lib/utils";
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

const messagesByCode: Record<string, string> = {
  WORKBENCH_UNKNOWN_OPERATION: "Unknown operation",
  WORKBENCH_AUTH_REQUIRED: "로그인이 필요합니다.",
  WORKBENCH_FORBIDDEN: "허용되지 않은 요청입니다.",
  WORKBENCH_REQUEST_TOO_LARGE: "요청 크기가 5 MiB를 초과했습니다.",
  WORKBENCH_UNAVAILABLE: "로컬 서버에 연결할 수 없습니다.",
  STORAGE_FULL: "로컬 저장 공간이 부족합니다. 한도를 늘리거나 필요 없는 항목을 삭제하세요.",
  STORAGE_SETTINGS_UNREADABLE: "저장 설정 JSON을 읽지 못했습니다. 앱 데이터 폴더의 media/.storage-limit.json을 확인하세요.",
  SQLITE_MEMORY_FULL: "SQLite 메모리가 부족합니다. 데이터베이스 캐시 한도를 낮추거나 다른 앱을 닫고 다시 시도하세요.",
  SCHEDULE_REVIEW_REQUIRED: "예약을 다시 미리 보고 확정하세요.",
};

export function Notice({ error }: { error?: unknown }) {
  const ui = useWorkspaceText();
  const code = error instanceof Error && "code" in error && typeof error.code === "string" ? error.code : undefined;
  const key = code && Object.hasOwn(messagesByCode, code) ? messagesByCode[code] : undefined;
  return error ? (
    <p
      role="alert"
      className="text-body text-status-danger bg-status-danger/10 rounded-card min-w-0 p-3 wrap-anywhere"
    >
      {ui(key ?? getErrorMessage(error))}
    </p>
  ) : null;
}

const focusClass =
  "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring";
export const selectClass = cn(
  "min-h-control w-full min-w-0 rounded-md border border-input bg-card px-3 py-1 text-body disabled:opacity-50",
  focusClass,
);
export const checkboxClass = cn("size-6 shrink-0 accent-primary", focusClass);
export const disclosureClass = cn(
  "text-body text-link min-h-control-compact w-fit max-w-full content-center cursor-pointer rounded-sm wrap-anywhere underline underline-offset-2",
  focusClass,
);
export const fieldClass = "grid min-w-0 gap-1 text-body font-medium";
export const sectionClass = "min-w-0 space-y-3 rounded-card border bg-card p-3";
export const hintClass = "text-meta text-muted-foreground wrap-anywhere";

const statusClasses = {
  neutral: "bg-muted text-foreground",
  warning: "bg-status-warning/10 text-status-warning",
  danger: "bg-status-danger/10 text-status-danger",
  success: "bg-status-success/10 text-status-success",
};

export function WorkbenchStatus({
  children,
  tone = "neutral",
  live = false,
}: {
  children: ReactNode;
  tone?: keyof typeof statusClasses;
  live?: boolean;
}) {
  return (
    <span
      role={live ? "status" : undefined}
      className={cn(
        badgeVariants({ variant: "outline" }),
        "text-meta min-h-6 max-w-full border-0 py-1 wrap-anywhere",
        statusClasses[tone],
      )}
    >
      {children}
    </span>
  );
}

export interface RuntimeModel {
  id: string;
  label: string;
  efforts: import("@/lib/cli-chat-preferences").Effort[];
  default_effort: import("@/lib/cli-chat-preferences").Effort | null;
  default: boolean;
}

export interface RuntimeInfo {
  id: string;
  label: string;
  installed: boolean;
  live_input?: boolean;
  version?: string | null;
  models?: RuntimeModel[];
  legacy_model?: string | null;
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
