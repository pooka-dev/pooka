export type Scalar = string | number | boolean | null;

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
  notice_run_id?:string|null;
  status:
    "READY" | "FAILED" | "EXECUTING" | "REVIEW_REQUIRED" | "DRAFT_READY" | "APPROVED" | "REJECTED";
  base_version_id: string;
  base_sha256: string;
  edit_revision_id?: string | null;
  workbook_id: string;
  source_id: string;
  targets: { target_ref: string; sheet: string; cell: string; expected_value: Scalar }[];
  evidence: { evidence_ref: string; text: string; location: string; notice_source?:{id:string;sha256:string;revision:string;origin:string;vendor:string;item:string} }[];
  a2ui?: import("@/lib/a2ui-protocol").A2uiWireMessage[];
  diagnostics: string[];
  changes: {
    basis?: "derived" | "direct";
    origin?: "user" | "model" | "notice" | null;
    target_ref: string;
    value: Scalar;
    evidence_refs: string[];
    row_key?: string | null;
    grounding?: Grounding | null;
    grounding_issues?: GroundingIssue[];
  }[];
  proposal_file_id?: string;
  excluded_changes?: DocumentRun["changes"];
  draft_file_id: string | null;
  is_current: boolean;
  workbook_filename: string;
  source_filename: string;
  created_at: string;
}
