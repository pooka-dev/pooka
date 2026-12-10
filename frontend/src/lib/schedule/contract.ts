// Compare current fields with backend/app/schemas/monitor.py. @proposed marks planned additions.

/** ISO 8601 timestamp with offset, as serialized by FastAPI. */
export type IsoDateTime = string;

/** Calendar weekday as Python `date.weekday()`: 0 = Monday … 6 = Sunday. */
export type Weekday = 0 | 1 | 2 | 3 | 4 | 5 | 6;

// The API may also return a canvas or summary error code outside this list.
export const SCHEDULE_STATUS_CODES = [
  "READY",
  "NOTICE_CONFIRMATION_REQUIRED",
  "NOTICE_SUPERSEDED",
  "CHECKLIST_POSTED",
  "QUEUED",
  "RUNNING",
  "SUMMARIZING",
  "RUNNING_PROMPT",
  "PROMPT_COMPLETED",
  "WAITING_AUTH",
  "WAITING_CAPTCHA",
  "SKIPPED_CAPTCHA",
  "CHANGED",
  "BASELINE_SAVED",
  "COLLECTED",
  "SKIPPED_NO_CHANGE",
  "SKIPPED_MISSED",
  "EXPIRED",
  "INCOMPLETE",
  "SCOPE_MISMATCH",
  "BROWSER_MISSING",
  "CHROME_MISSING",
  "CHROME_TAB_CLOSED",
  "BROWSER_ERROR",
  "STORAGE_FULL",
  "SUMMARY_FAILED",
  "PROMPT_FAILED",
  "RUNNER_UNAVAILABLE",
  "PROMPT_REVOKED",
  "PROMPT_LEASE_SHORT",
  "TASK_SOURCE_UNAVAILABLE",
  "INTERRUPTED",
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

export type PromptEngine = "claude" | "codex" | "agy" | "local";

export type ScheduleTaskKind =
  | "web"
  | "reminder"
  | "checklist"
  | "review"
  | "summary"
  | "modify"
  | "prompt";
export interface RunChecklistItem {
  label: string;
  checked: boolean;
}

export type ScheduleAction = "run" | "resume" | "confirm" | "skip" | "cancel";

export interface MonitorResponseScope {
  path: string;
  field: string;
  account_field?: string;
}

/** GET /api/v1/conversations/{room}/monitors → MonitorView[] */
export interface MonitorView {
  id: string;
  name: string;
  url: string;
  selector: string;
  summary_engine: SummaryEngine;
  prompt_engine?: PromptEngine | null;
  prompt_model?: string | null;
  prompt_effort?: string | null;
  browser?: "ego-lite" | "chrome";
  skip_captcha?: boolean;
  keep_screenshots?: boolean;
  allow_external: boolean;
  account: string | null;
  /** "HH:MM" in `timezone`; null for minute intervals. */
  at_time: string | null;
  weekday: Weekday | null;
  response_scope: MonitorResponseScope | null;
  interval_minutes: number;
  /** IANA zone, backend default "UTC". */
  timezone: string;
  enabled: boolean;
  next_due: IsoDateTime;
  missed_count: number;
  active_id?: string | null;
  task?: {
    kind: ScheduleTaskKind;
    instruction: string;
    items?: string[] | null;
    source_id?: string | null;
    source_file_ids?: string[];
    monitor_rule_ids?: string[];
    notice_scope?: NoticeScope | null;
    change?: FixedNoticeCell | null;
  } | null;
  /** Typed as string by the backend today (G6). */
  last_status: ScheduleStatusCode | (string & {});
  /** @proposed G1 – present on the cross-room list only. */
  room?: { id: string; title: string };
}

/** GET …/{rule_id}/history → RunView[] (latest 100, newest first) */
export interface RunView {
  rule_id?: string;
  business_date?: string | null;
  notice_review?: NoticeReview | null;
  document_run_id?: string | null;
  id: string;
  status: ScheduleStatusCode | (string & {});
  created_at: IsoDateTime;
  summary: string;
  source_url: string;
  source_file_id: string | null;
  screenshot_file_id?: string | null;
  screenshot_expires_at?: IsoDateTime | null;
  screenshot_status?: string | null;
  checkpoint?: string | null;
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

export interface NoticeScope {
  origin: string;
  vendor: string;
  workbook_id: string;
  targets: { item: string; sheet: string; cell: string }[];
  source_ids: string[];
  business_date_policy?: "occurrence_local_date";
}

export interface NoticeCandidate {
  id: string;
  filename: string;
  origin: string;
  vendor: string;
  revision: string;
  posted: string | null;
  start: string | null;
  end: string | null;
  withdrawn: string | null;
  replaces: string;
  reason: string;
  prices: Record<string, {value: number; text: string; location: string}>;
}

export interface NoticeReview {
  business_date: string;
  candidates: NoticeCandidate[];
  selected: Record<string, string>;
  choices?: Record<string, string>;
  reason: string;
  version: string;
}

export interface RoomSource { id: string; filename: string; format: "text" | "workbook" }
export interface FixedNoticeCell {workbook_id: string; sheet: string; cell: string; value: string | number | boolean | null}

export interface PromptSourceCandidate {
  id: string;
  kind: "file" | "web_rule";
  label: string;
  detail?: string | null;
  preselected: boolean;
  has_baseline?: boolean | null;
}

export interface PromptRunnerModel {
  id: string;
  label: string;
  efforts: string[];
  default_effort?: string | null;
}

export interface PromptRunnerOption {
  engine: PromptEngine;
  label: string;
  location: "local" | "external";
  available: boolean;
  detail: string;
  destination?: string | null;
  model?: string | null;
  models: PromptRunnerModel[];
  default_effort?: string | null;
}

export interface ScheduleDraftContextRead {
  suggested_prompt: string;
  prompt_from_previous_turn: boolean;
  previous_turn_available: boolean;
  sources: PromptSourceCandidate[];
  runners: PromptRunnerOption[];
  default_engine?: PromptEngine | null;
  default_model?: string | null;
  default_effort?: string | null;
  runner_notice?: "API_RUNNER_SCHEDULE_UNSUPPORTED" | null;
}
