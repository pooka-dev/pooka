import type { Ref } from "react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { outboundReviewText } from "./outbound-review-copy";
import type { OutboundReview } from "./outbound-review";
import { hintClass } from "./shared";

const headings = {
  legacy: "ready",
  safe: "ready",
  "review-required": "review",
  blocked: "blocked",
  expired: "expired",
  "version-conflict": "conflict",
  unavailable: "unavailable",
} as const;

const blockReasons = {
  "rules-only": "rulesOnly",
  "known-value": "knownValue",
  "restricted-text": "restrictedText",
  protection: "protection",
} as const;

export function OutboundReviewFeedback({
  review,
  heading,
  runtimeLabel,
}: {
  review: OutboundReview;
  heading: Ref<HTMLHeadingElement>;
  runtimeLabel: string;
}) {
  const ui = useWorkspaceText();
  const text = (key: Parameters<typeof outboundReviewText>[1]) =>
    outboundReviewText(ui.locale, key);
  const { kind } = review;
  const danger = kind === "blocked" || kind === "unavailable";
  const warning = kind === "review-required" || kind === "expired" || kind === "version-conflict";
  let detail: string | undefined;
  switch (kind) {
    case "blocked":
      detail =
        review.reason === "check-timeout"
          ? ui("개인정보 검사 시간이 초과되었습니다.") + " " + text("unavailableHelp")
          : review.reason === "check-busy"
            ? ui("다른 개인정보 검사가 진행 중입니다.") + " " + text("unavailableHelp")
            : text(blockReasons[review.reason]);
      break;
    case "review-required":
      detail = text("reviewWarning");
      break;
    case "safe":
      detail = text("structuredOnly");
      break;
    case "legacy":
      detail = ui(
        "이번에 {0}에 보낼 내용입니다. 원문이 남아 있으면 마스킹 표현을 추가한 뒤 다시 확인하세요.",
        [runtimeLabel],
      );
      break;
    case "expired":
      detail = ui("미리보기가 만료됐습니다. 전송 내용을 다시 확인하세요.");
      break;
    case "version-conflict":
      detail = text("conflictHelp");
      break;
    case "unavailable":
      detail = text("unavailableHelp");
      break;
  }
  return (
    <div
      className={cn("min-w-0 space-y-1 wrap-anywhere", {
        "text-status-danger": danger,
        "text-status-warning": warning,
      })}
    >
      <h3 ref={heading} tabIndex={-1} className="text-heading font-semibold">
        {text(headings[kind])}
      </h3>
      {detail && (
        <p role={danger ? "alert" : warning ? "status" : undefined} className="text-body">
          {detail}
        </p>
      )}
    </div>
  );
}

export type ReviewRecovery = "terms" | "evidence" | "local" | "manual" | "latest-edit";

export function OutboundReviewRecovery({
  canChooseLocal,
  versionConflict,
  recover,
}: {
  canChooseLocal: boolean;
  versionConflict: boolean;
  recover: (target: ReviewRecovery) => void;
}) {
  const ui = useWorkspaceText();
  const text = (key: Parameters<typeof outboundReviewText>[1]) =>
    outboundReviewText(ui.locale, key);
  const actions: { target: ReviewRecovery; label: string }[] = versionConflict
    ? [{ target: "latest-edit", label: text("latest") }]
    : [
        { target: "terms", label: text("terms") },
        { target: "evidence", label: text("evidence") },
        ...(canChooseLocal ? [{ target: "local" as const, label: text("local") }] : []),
        { target: "manual", label: ui("변경 값 직접 입력") },
      ];
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-2">
        {actions.map(({ target, label }) => (
          <Button
            key={target}
            type="button"
            size="sm"
            variant="outline"
            onClick={() => recover(target)}
          >
            {label}
          </Button>
        ))}
      </div>
      {!canChooseLocal && !versionConflict && <p className={hintClass}>{text("noLocal")}</p>}
    </div>
  );
}
