export const statuses = ["pass", "fail", "skipped", "pytest", "deferred", "error"] as const;
export type EvalStatus = (typeof statuses)[number];
export type Disposition = "runner" | "pytest" | "deferred";

export interface EvalCase {
  id: string;
  suite: string;
  stage: string;
  route: string;
  tdd: string[];
  disposition: Disposition;
  effects: string[];
  detail?: string;
}

export interface EvalResult {
  status: EvalStatus;
  elapsed?: number;
  outcome?: string;
  reason?: string;
  mismatch?: string;
  effects?: Record<string, number>;
  fields?: string[];
}

export interface EvalSnapshot {
  availability: "ready" | "offline" | "token";
  cases: EvalCase[];
  results: Record<string, EvalResult>;
  report: "loaded" | "missing" | "invalid";
}
