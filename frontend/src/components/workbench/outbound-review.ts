import { z } from "zod";
import type { WorkAlias } from "./alias-panel";

export interface ExecutionScope {
  engine: string;
  evidence_refs: string[];
  additional_terms?: string[];
  additional_aliases?: WorkAlias[];
}

const previewResponse = z.object({
  preview_id: z.string().min(1),
  expires_in_seconds: z.number().finite().nonnegative(),
  payload: z.object({}).passthrough(),
  destination: z.string().min(1),
  body: z.string().min(1),
  body_sha256: z.string().regex(/^[0-9a-f]{64}$/),
  body_bytes: z.number().int().positive(),
});

export type OutboundPreview = z.infer<typeof previewResponse>;
type PreparedPreview = {
  kind: "legacy" | "safe" | "review-required";
  preview: OutboundPreview;
};
type BlockedPreview = {
  kind: "blocked";
  reason: "rules-only" | "check-timeout" | "check-busy" | "protection" | "known-value" | "restricted-text";
};

export type OutboundReviewDecision =
  | { kind: "safe" | "review-required" }
  | { kind: "blocked"; reason: "known-value" | "restricted-text" };

export type OutboundReviewFailure =
  | BlockedPreview
  | { kind: "expired" | "version-conflict" | "unavailable" };

export type OutboundReview = PreparedPreview | OutboundReviewFailure;

export type OutboundApproval =
  | { kind: "consent"; previewId: string }
  | { kind: "review-and-consent"; previewId: string };

export interface OutboundReviewAdapter {
  prepare(path: string, scope: ExecutionScope): Promise<OutboundReview>;
  execute(path: string, scope: ExecutionScope, approval: OutboundApproval): Promise<unknown>;
}

export function adaptOutboundPreview(
  response: unknown,
  decision?: OutboundReviewDecision,
): OutboundReview {
  if (decision?.kind === "blocked") return decision;
  const preview = previewResponse.safeParse(response);
  return preview.success
    ? { kind: decision?.kind ?? "legacy", preview: preview.data }
    : { kind: "unavailable" };
}

const rulesOnly =
  "검증된 NER 프로필이 없어 문장이 포함된 자료를 외부로 보낼 수 없습니다. " +
  "기기 내 실행기를 사용하거나 검증된 한국어 NER 프로필을 설치하세요.";

export function adaptOutboundFailure(error: unknown): OutboundReviewFailure {
  const code = error instanceof Error && "code" in error ? error.code : undefined;
  if (code === "PREVIEW_EXPIRED") return { kind: "expired" };
  if (code === "VERSION_CONFLICT") return { kind: "version-conflict" };
  if (code !== "PROTECTION_BLOCKED" || !(error instanceof Error)) return { kind: "unavailable" };

  switch (error.message) {
    case rulesOnly:
      return { kind: "blocked", reason: "rules-only" };
    case "개인정보 검사 시간이 초과되었습니다.":
      return { kind: "blocked", reason: "check-timeout" };
    case "다른 개인정보 검사가 진행 중입니다.":
      return { kind: "blocked", reason: "check-busy" };
    default:
      return { kind: "blocked", reason: "protection" };
  }
}

export function outboundApproval(
  review: OutboundReview | undefined,
  expiresAt: number,
  now: number,
  reviewed: boolean,
  consent: boolean,
): OutboundApproval | undefined {
  if (!review || !("preview" in review) || now >= expiresAt || !consent) return;
  const previewId = review.preview.preview_id;
  if (review.kind !== "review-required") return { kind: "consent", previewId };
  if (reviewed) return { kind: "review-and-consent", previewId };
}
