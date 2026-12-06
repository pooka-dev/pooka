import { z } from "zod";
import { executeDocumentRun, previewDocumentRun } from "@/api/document-runs";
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
  confirmation: z.enum(["consent", "review-and-consent"]).optional(),
  residual_text: z
    .array(
      z.object({
        field: z.string().nullish(),
        target_ref: z.string().nullish(),
        evidence_ref: z.string().nullish(),
      }),
    )
    .optional(),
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
  | { kind: "review-and-consent"; previewId: string; bodySha256: string; destination: string };

export interface OutboundReviewAdapter {
  prepare(path: string, scope: ExecutionScope): Promise<OutboundReview>;
  execute(path: string, scope: ExecutionScope, approval: OutboundApproval): Promise<unknown>;
}

/** The server's `confirmation` decides unless a caller adds a stricter decision. Without it the preview is `legacy`. */
export function adaptOutboundPreview(
  response: unknown,
  decision?: OutboundReviewDecision,
): OutboundReview {
  if (decision?.kind === "blocked") return decision;
  const parsed = previewResponse.safeParse(response);
  if (!parsed.success) return { kind: "unavailable" };
  const preview = parsed.data;
  const server =
    preview.confirmation === "review-and-consent"
      ? "review-required"
      : preview.confirmation === "consent"
        ? "safe"
        : "legacy";
  return { kind: server === "review-required" ? server : (decision?.kind ?? server), preview };
}

const rulesOnly =
  "검증된 NER 프로필이 없어 문장이 포함된 자료를 외부로 보낼 수 없습니다. " +
  "기기 내 실행기를 사용하거나 검증된 한국어 NER 프로필을 설치하세요.";

export function adaptOutboundFailure(error: unknown): OutboundReviewFailure {
  const code = error instanceof Error && "code" in error ? error.code : undefined;
  if (code === "PREVIEW_EXPIRED" || code === "REVIEW_CONFIRMATION_REQUIRED") return { kind: "expired" };
  if (code === "KNOWN_VALUE_REMAINS") return { kind: "blocked", reason: "known-value" };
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
  const { preview_id: previewId, body_sha256: bodySha256, destination } = review.preview;
  if (review.kind !== "review-required") return { kind: "consent", previewId };
  if (reviewed) return { kind: "review-and-consent", previewId, bodySha256, destination };
}

/** The document run's `/preview` and `/execute` contract, including the 007-A review confirmation. */
export const documentReviewAdapter: OutboundReviewAdapter = {
  async prepare(path, scope) {
    return adaptOutboundPreview(await previewDocumentRun(path, { ...scope, allow_external: false }));
  },
  execute(path, scope, approval) {
    return executeDocumentRun(path, {
      ...scope,
      allow_external: true,
      preview_id: approval.previewId,
      ...(approval.kind === "review-and-consent" && {
        review_confirmation: {
          reviewed: true,
          body_sha256: approval.bodySha256,
          destination: approval.destination,
        },
      }),
    });
  },
};
