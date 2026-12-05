import { afterEach, expect, it, vi } from "vitest";
import { ApiError, apiClient } from "@/lib/api-client";
import {
  adaptOutboundFailure,
  adaptOutboundPreview,
  documentReviewAdapter,
  outboundApproval,
} from "./outbound-review";

afterEach(() => vi.restoreAllMocks());

const preview = {
  preview_id: "synthetic-once",
  expires_in_seconds: 90,
  destination: "https://inference.example.test/v1/chat/completions",
  body: '{ "messages": [] }\n',
  body_sha256: "0".repeat(64),
  body_bytes: 19,
  payload: { messages: [] },
};

it("keeps the legacy response unclassified and preserves the server bytes and destination", () => {
  const legacy = adaptOutboundPreview(preview);
  expect(legacy).toEqual({ kind: "legacy", preview });
  const safe = adaptOutboundPreview(preview, { kind: "safe" });
  expect(safe).toEqual({ kind: "safe", preview });
  expect(outboundApproval(legacy, 90, 89, false, true)).toEqual({
    kind: "consent",
    previewId: preview.preview_id,
  });
  expect(outboundApproval(safe, 90, 89, false, true)).toEqual({
    kind: "consent",
    previewId: preview.preview_id,
  });
  const malformed = adaptOutboundPreview({ ...preview, body: null });
  expect(malformed).toEqual({ kind: "unavailable" });
  expect(outboundApproval(malformed, 90, 89, true, true)).toBeUndefined();
});

it("keeps legacy checks blocked and drops previews blocked by either server policy", () => {
  const rulesOnly = adaptOutboundFailure(new ApiError(
    422,
    "검증된 NER 프로필이 없어 문장이 포함된 자료를 외부로 보낼 수 없습니다. 기기 내 실행기를 사용하거나 검증된 한국어 NER 프로필을 설치하세요.",
    { code: "PROTECTION_BLOCKED" },
  ));
  const checkFailed = adaptOutboundFailure(new ApiError(422, "synthetic detail", {
    code: "PROTECTION_BLOCKED",
  }));
  const timeout = adaptOutboundFailure(new ApiError(422, "개인정보 검사 시간이 초과되었습니다.", {
    code: "PROTECTION_BLOCKED",
  }));
  expect(rulesOnly).toEqual({ kind: "blocked", reason: "rules-only" });
  expect(checkFailed).toEqual({ kind: "blocked", reason: "protection" });
  expect(timeout).toEqual({ kind: "blocked", reason: "check-timeout" });
  for (const reason of ["known-value", "restricted-text"] as const) {
    const blocked = adaptOutboundPreview(preview, { kind: "blocked", reason });
    expect(blocked).toEqual({ kind: "blocked", reason });
    expect(outboundApproval(blocked, 90, 89, true, true)).toBeUndefined();
  }
  expect(outboundApproval(rulesOnly, 90, 89, true, true)).toBeUndefined();
  expect(outboundApproval(checkFailed, 90, 89, true, true)).toBeUndefined();
});

it("binds separate review and consent to a single unexpired preview", () => {
  const warning = adaptOutboundPreview(preview, { kind: "review-required" });
  expect(outboundApproval(warning, 90, 89, true, false)).toBeUndefined();
  expect(outboundApproval(warning, 90, 89, false, true)).toBeUndefined();
  expect(outboundApproval(warning, 90, 90, true, true)).toBeUndefined();
  expect(outboundApproval(warning, 90, 89, true, true)).toEqual({
    kind: "review-and-consent",
    previewId: preview.preview_id,
    bodySha256: preview.body_sha256,
    destination: preview.destination,
  });
});

it("follows the server confirmation and never infers review from the body", () => {
  const residual = { ...preview, confirmation: "review-and-consent", residual_text: [{ evidence_ref: "e1" }] };
  expect(adaptOutboundPreview(residual)).toMatchObject({ kind: "review-required" });
  expect(adaptOutboundPreview(residual, { kind: "safe" })).toMatchObject({ kind: "review-required" });
  expect(adaptOutboundPreview({ ...preview, confirmation: "consent", residual_text: [] })).toMatchObject({
    kind: "safe",
  });
  expect(adaptOutboundPreview({ ...preview, body: '{"text":"Synthetic prose"}' })).toMatchObject({
    kind: "legacy",
  });
  expect(adaptOutboundPreview({ ...preview, confirmation: "skip-review" })).toEqual({ kind: "unavailable" });
});

it("maps a remaining known value to the known-value block and a missing review to a fresh preview", () => {
  const known = adaptOutboundFailure(new ApiError(422, "synthetic", { code: "KNOWN_VALUE_REMAINS" }));
  expect(known).toEqual({ kind: "blocked", reason: "known-value" });
  expect(outboundApproval(known, 90, 1, true, true)).toBeUndefined();
  expect(
    adaptOutboundFailure(new ApiError(422, "synthetic", { code: "REVIEW_CONFIRMATION_REQUIRED" })),
  ).toEqual({ kind: "expired" });
});

it("sends the review confirmation for the reviewed body and destination with the consent", async () => {
  const post = vi.spyOn(apiClient, "post").mockResolvedValue({});
  const scope = { engine: "managed", evidence_refs: ["e1"] };
  await documentReviewAdapter.execute("/run", scope, {
    kind: "review-and-consent",
    previewId: "once",
    bodySha256: "a".repeat(64),
    destination: preview.destination,
  });
  expect(post).toHaveBeenLastCalledWith("/run/execute", {
    ...scope,
    allow_external: true,
    preview_id: "once",
    review_confirmation: { reviewed: true, body_sha256: "a".repeat(64), destination: preview.destination },
  });
  await documentReviewAdapter.execute("/run", scope, { kind: "consent", previewId: "plain" });
  expect(post).toHaveBeenLastCalledWith("/run/execute", {
    ...scope,
    allow_external: true,
    preview_id: "plain",
  });
});

it("distinguishes a server expiry, a version conflict and a failed preview", () => {
  for (const [code, kind] of [
    ["PREVIEW_EXPIRED", "expired"],
    ["VERSION_CONFLICT", "version-conflict"],
    ["OTHER", "unavailable"],
  ]) {
    const failure = adaptOutboundFailure(new ApiError(409, "synthetic detail", { code }));
    expect(failure).toEqual({ kind });
    expect(outboundApproval(failure, 90, 1, true, true)).toBeUndefined();
  }
});
