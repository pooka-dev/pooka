"use client";

import { useEffect, useRef } from "react";
import { Button } from "@/components/ui/button";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { outboundReviewText } from "./outbound-review-copy";
import { OutboundPreviewBody } from "./outbound-preview-body";
import {
  OutboundReviewFeedback,
  OutboundReviewRecovery,
  type ReviewRecovery,
} from "./outbound-review-feedback";
import type { OutboundApproval, OutboundReview } from "./outbound-review";
import { Notice, checkboxClass, hintClass } from "./shared";
import { useOutboundReview } from "./use-outbound-review";

export function ExternalPreview({
  runtimeLabel,
  excerpts,
  disabled,
  rechecking,
  canChooseLocal,
  prepare,
  execute,
  recover,
}: {
  runtimeLabel: string;
  excerpts: { evidence_ref: string; location: string }[];
  disabled: boolean;
  rechecking: boolean;
  canChooseLocal: boolean;
  prepare: () => Promise<OutboundReview>;
  execute: (approval: OutboundApproval) => Promise<unknown>;
  recover: (target: ReviewRecovery) => void;
}) {
  const ui = useWorkspaceText();
  const text = (key: Parameters<typeof outboundReviewText>[1]) =>
    outboundReviewText(ui.locale, key);
  const previewButton = useRef<HTMLButtonElement>(null);
  const resultHeading = useRef<HTMLHeadingElement>(null);
  const review = useOutboundReview(prepare, execute);
  const { phase, preview, executeError, confirmation } = review;
  const kind = review.review?.kind;
  const expired = kind === "expired";
  const warning = kind === "review-required";
  const preparing = phase === "preparing";
  const busy = preparing || phase === "executing";
  const previewToRead = preview ?? review.expiredPreview;
  const showRecovery = (kind && kind !== "safe") || phase === "closed" || phase === "execute-error";

  useEffect(() => {
    if (!kind && phase !== "execute-error") return;
    const active = document.activeElement;
    if (active !== document.body && active !== previewButton.current) return;
    if (expired) previewButton.current?.focus();
    else resultHeading.current?.focus();
  }, [kind, phase, expired]);

  return (
    <section className="rounded-card min-w-0 space-y-3 border p-3" aria-label={text("section")}>
      <Button
        ref={previewButton}
        type="button"
        size="sm"
        variant="outline"
        disabled={disabled && !busy}
        aria-disabled={disabled || busy}
        onClick={() => {
          if (!disabled && !busy) void review.request();
        }}
      >
        {text(rechecking || phase !== "initial" ? "refresh" : "preview")}
      </Button>
      {busy && (
        <p role="status" className={hintClass}>
          {preparing ? ui("기기에서 가명처리 중…") : ui("처리 중…")}
        </p>
      )}
      {review.review && (
        <OutboundReviewFeedback
          review={review.review}
          heading={resultHeading}
          runtimeLabel={runtimeLabel}
        />
      )}
      {phase === "execute-error" && (
        <>
          <h3 ref={resultHeading} tabIndex={-1} className="text-heading font-semibold">
            {text("executeError")}
          </h3>
          <Notice error={executeError} />
        </>
      )}
      {phase === "closed" && (
        <p role="status" className={hintClass}>
          {text("closed")}
        </p>
      )}
      {previewToRead && <OutboundPreviewBody preview={previewToRead} excerpts={excerpts} />}
      {showRecovery && (
        <OutboundReviewRecovery
          canChooseLocal={canChooseLocal}
          versionConflict={kind === "version-conflict"}
          recover={(target) => {
            if (target !== "latest-edit") review.close();
            recover(target);
          }}
        />
      )}
      {preview && (
        <div className="space-y-3">
          {warning && (
            <label className="text-body flex items-start gap-2">
              <input
                type="checkbox"
                className={checkboxClass}
                disabled={disabled}
                checked={confirmation.reviewed}
                onChange={(event) => review.setReviewed(event.target.checked)}
              />
              {text("reviewed")}
            </label>
          )}
          <label className="text-body flex items-start gap-2">
            <input
              type="checkbox"
              className={checkboxClass}
              disabled={disabled || (warning && !confirmation.reviewed)}
              checked={confirmation.consent}
              onChange={(event) => review.setConsent(event.target.checked)}
            />
            {ui("확인한 내용을 {0}에 전송하는 데 동의합니다.", [runtimeLabel])}
          </label>
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              size="decision"
              disabled={disabled || !confirmation.consent}
              onClick={() => void review.submit()}
            >
              {ui("승인한 내용으로 실행")}
            </Button>
            <Button
              type="button"
              variant="ghost"
              onClick={() => {
                review.close();
                previewButton.current?.focus();
              }}
            >
              {text("cancel")}
            </Button>
          </div>
        </div>
      )}
    </section>
  );
}
