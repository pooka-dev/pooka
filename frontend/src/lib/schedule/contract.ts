/**
 * Schedule (web monitoring) API contract shared by the schedule UI parts.
 *
 * "Current" types mirror backend/app/schemas/monitor.py. Types and fields marked
 * `@proposed G#` are the additions in plans/schedule/contract.md and do not exist
 * in the backend yet; remove the tag when the backend ships them.
 */

/** ISO 8601 timestamp with offset, as serialized by FastAPI. */
export type IsoDateTime = string;

/** Calendar weekday as Python `date.weekday()`: 0 = Monday … 6 = Sunday. */
export type Weekday = 0 | 1 | 2 | 3 | 4 | 5 | 6;

/**
 * Codes the backend monitoring service writes to `last_status` and run `status`.
 * The last block comes from `AppException.code` raised while reading a canvas or
 * summarizing (services/monitoring/service.py `run_job`), so the set is open until G6.
 */
export const SCHEDULE_STATUS_CODES = [
  "READY",
  "CHECKLIST_POSTED",
  "QUEUED",
  "RUNNING",
  "SUMMARIZING",
  "WAITING_AUTH",
  "CHANGED",
  "BASELINE_SAVED",
  "COLLECTED",
  "SKIPPED_NO_CHANGE",
  "SKIPPED_MISSED",
  "EXPIRED",
  "INCOMPLETE",
  "SCOPE_MISMATCH",
  "BROWSER_MISSING",
  "BROWSER_ERROR",
  "STORAGE_FULL",
  "SUMMARY_FAILED",
  "CANCELLED",
  "EXTERNAL_CONSENT_REQUIRED",
  "RULES_ONLY_FREE_TEXT",
  "SUMMARY_LEASE_SHORT",
  "SUMMARY_REVOKED",
  "OCR_MISSING",
  "OCR_UNCERTAIN",
  "PROTECTION_BLOCKED",
] as const;

export type ScheduleStatusCode = (typeof SCHEDULE_STATUS_CODES)[number];

/** `PLANNED` marks an occurrence that has no run yet (G2). */
export type OccurrenceStatus = ScheduleStatusCode | "PLANNED";

export type SummaryEngine =
  "diff" | "local" | "claude-local" | "managed" | "claude-managed" | "company";

export type ScheduleTaskKind = "web" | "reminder" | "checklist" | "review" | "summary" | "modify";
export interface RunChecklistItem {
  label: string;
  checked: boolean;
}

export type ScheduleAction = "run" | "resume" | "confirm" | "skip" | "cancel";

/** GET /api/v1/conversations/{room}/monitors → MonitorView[] */
export interface MonitorView {
  id: string;
  name: string;
  url: string;
  selector: string;
  summary_engine: SummaryEngine;
  allow_external: boolean;
  account: string | null;
  /** "HH:MM" in `timezone`; null for minute intervals. */
  at_time: string | null;
  weekday: Weekday | null;
  response_scope: { path: string; field: string } | null;
  interval_minutes: number;
  /** IANA zone, backend default "UTC". */
  timezone: string;
  enabled: boolean;
  next_due: IsoDateTime;
  missed_count: number;
  /** Typed as string by the backend today (G6). */
  last_status: ScheduleStatusCode | (string & {});
  /** @proposed G1 – present on the cross-room list only. */
  room?: { id: string; title: string };
}

/** GET …/{rule_id}/history → RunView[] (latest 100, newest first) */
export interface RunView {
  id: string;
  status: ScheduleStatusCode | (string & {});
  created_at: IsoDateTime;
  summary: string;
  source_url: string;
  source_file_id: string | null;
  checklist?: RunChecklistItem[];
  /** @proposed G3 – "<ISO>", "missed:<ISO>" or "manual:<uuid>"; stored on the model already. */
  occurrence?: string;
  /** @proposed G3 */
  planned_at?: IsoDateTime | null;
  /** @proposed G3 */
  started_at?: IsoDateTime | null;
  /** @proposed G3 */
  finished_at?: IsoDateTime | null;
}

/** @proposed G2 – GET /api/v1/monitors/occurrences?from=&to= */
export interface ScheduleOccurrence {
  rule_id: string;
  room: { id: string; title: string };
  occurrence: string;
  planned_at: IsoDateTime;
  timezone: string;
  run_id: string | null;
  status: OccurrenceStatus;
  started_at: IsoDateTime | null;
  finished_at: IsoDateTime | null;
}

export type RunStepKey = "open" | "read" | "compare" | "summarize" | "save";
export type RunStepStatus = "done" | "running" | "stopped" | "skipped" | "pending";

/** @proposed G4 */
export interface RunStep {
  key: RunStepKey;
  status: RunStepStatus;
  started_at: IsoDateTime | null;
  finished_at: IsoDateTime | null;
  /** Where the step ran; external steps link to the existing consent record. */
  location: "device" | "external";
  outputs: Array<{
    kind: "screenshot" | "table" | "diff" | "summary" | "report";
    file_id: string | null;
    label: string;
  }>;
  model_calls: number;
}

/** @proposed G5 – a guess never changes the run status. */
export interface RunFailure {
  stopped_step: RunStepKey;
  screenshot_file_id: string | null;
  captured_at: IsoDateTime | null;
  guess: {
    text: string;
    evidence: string;
    engine: string;
    on_device: boolean;
  } | null;
}

/** @proposed G4/G5 – GET …/{rule_id}/runs/{run_id} */
export interface RunDetail extends RunView {
  steps: RunStep[];
  failure: RunFailure | null;
}
