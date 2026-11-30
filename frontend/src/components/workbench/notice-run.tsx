"use client";

import { createContext, useContext, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { getFileUrl } from "@/lib/file-api";
import { apiClient } from "@/lib/api-client";
import type { NoticeReview, NoticeScope } from "@/lib/schedule/contract";
import { useWorkspaceText } from "@/lib/workspace-copy";
import type { AttentionItem } from "./attention";
import { roomPath, Notice, fieldClass, hintClass, selectClass, useWorkbenchAction } from "./shared";

const reasons: Record<string, string> = {
  NOTICE_SCAN_LIMIT:
    "검사할 첨부의 파일 수 또는 크기가 한도를 넘었습니다. 불필요한 첨부를 분리하세요.",
  UPGRADE_CONFIRMATION_REQUIRED:
    "업그레이드한 예약입니다. 공지 등록 관리에서 원본을 확인하고 재등록하세요.",
  DUPLICATE_NOTICE: "같은 내용의 등록 공지",
  DISMISSED: "해제됨",
  OVERSIZED: "공지 검사 한도인 4 MiB를 넘었습니다. 이 회차에 필요 없는 첨부는 제외하세요.",
  REGISTRATION_REQUIRED: "등록할 공지를 확인하세요.",
  REGISTERED_BYTES_CHANGED: "등록 이후 원본이 바뀌었습니다. 현재 파일을 확인하고 다시 등록하세요.",
  NO_EFFECTIVE_NOTICE: "기준일에 적용할 공지를 등록하세요.",
  UNVERIFIED_ORIGIN: "출처가 확인되지 않은 별첨이 있습니다.",
  AMBIGUOUS_EFFECT: "같은 항목에 유효한 개정이 여러 개입니다.",
  AMBIGUOUS_REPLACEMENT: "정정의 적용 기간과 승계 항목을 확인하세요.",
  UNSTRUCTURED_NOTE: "공지 비고의 적용 조건을 확인하세요.",
  INVALID_DOCUMENT: "장부 형식과 대상 시트·셀을 확인하세요.",
  INVALID_NOTICE: "공지 형식이나 단가 표기를 확인하세요.",
  SOURCE_UNAVAILABLE: "등록한 원본을 찾을 수 없습니다.",
  CANDIDATES_CHANGED: "후보가 바뀌었습니다. 현재 근거를 확인하세요.",
  WORKBOOK_EDIT_PENDING: "장부의 편집 사본을 먼저 처리하세요.",
  WORKBOOK_UNAVAILABLE: "방에서 장부를 찾을 수 없습니다.",
  TARGET_TYPE_MISMATCH: "대상 셀의 금액 형식을 확인하세요.",
  NOTICE_SUPERSEDED: "최근 회차에서 확정됨",
  OUT_OF_SCOPE: "지정 범위 밖",
  OUTSIDE_PERIOD: "적용 기간 밖",
  WITHDRAWN: "철회됨",
};

export function NoticeRun({
  review,
  scope,
  status,
  path,
  rulePath,
  enabled,
  refresh,
}: {
  review: NoticeReview;
  scope: NoticeScope;
  status: string;
  path: string;
  rulePath: string;
  enabled: boolean;
  refresh: () => Promise<unknown>;
}) {
  const ui = useWorkspaceText();
  const [choices, setChoices] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      Object.entries(review.choices ?? {}).filter(([item, id]) =>
        review.candidates.some((c) => c.id === id && !c.reason && Object.hasOwn(c.prices, item)),
      ),
    ),
  );
  const action = useWorkbenchAction(refresh);
  const [confirmation, setConfirmation] = useState<{ id: string; dismiss: boolean } | null>(null);
  const preview = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    if (confirmation) preview.current?.focus();
  }, [confirmation]);
  const register = useWorkbenchAction(async () => {
    setConfirmation(null);
    await refresh();
  });
  const held = status === "NOTICE_CONFIRMATION_REQUIRED";
  return (
    <section className="space-y-2" aria-label={ui("회차 공지 근거")}>
      <p className="font-medium">{ui("업무 기준일 · {0}", [review.business_date])}</p>
      {review.reason && <p role="status">{ui(reasons[review.reason] ?? review.reason)}</p>}
      {review.candidates.length > 0 && (
        <details open={held}>
          <summary>{ui("공지 후보 {0}개", [review.candidates.length])}</summary>
          <ul className="space-y-2">
            {review.candidates.map((c) => (
              <li key={c.id} className="border-l-2 pl-2 wrap-anywhere">
                <p>
                  {c.reason === "SOURCE_UNAVAILABLE" ? (
                    c.filename || c.id
                  ) : (
                    <a
                      className="text-link underline"
                      href={getFileUrl(c.id) + "?disposition=attachment"}
                      download
                    >
                      {c.filename || c.id}
                    </a>
                  )}{" "}
                  {c.revision && "· " + c.revision}
                </p>
                {c.withdrawn && <p className={hintClass}>{ui("철회일 · {0}", [c.withdrawn])}</p>}
                <p className={hintClass}>
                  {[c.origin, c.vendor, c.start && c.start + " ~ " + (c.end ?? ui("종료일 없음"))]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
                {held &&
                  enabled &&
                  (c.reason === "OVERSIZED" ||
                    (c.reason === "REGISTRATION_REQUIRED" && !scope.source_ids.includes(c.id))) &&
                  (confirmation?.id === c.id ? (
                    <div>
                      <p ref={preview} tabIndex={-1}>
                        {ui(
                          confirmation.dismiss
                            ? "이 예약은 다시 등록할 때까지 같은 내용의 첨부를 비교 대상에서 제외합니다."
                            : "이 원본의 발행처를 확인하고 예약에 등록합니다.",
                        )}
                      </p>
                      <Button
                        disabled={register.isPending}
                        onClick={() =>
                          register.mutate(async () => {
                            await apiClient.patch(rulePath + "/notices", {
                              confirmed: true,
                              register_ids: confirmation.dismiss ? [] : [c.id],
                              remove_ids: confirmation.dismiss ? [c.id] : [],
                            });
                            if (confirmation.dismiss) {
                              setConfirmation(null);
                              await apiClient.post(path + "/notice-review", {
                                version: review.version,
                              });
                            }
                          })
                        }
                      >
                        {ui(
                          confirmation.dismiss
                            ? "제외하고 이 회차 다시 준비"
                            : "공지 등록 변경 확정",
                        )}
                      </Button>
                      <Button
                        variant="ghost"
                        disabled={register.isPending}
                        onClick={() => setConfirmation(null)}
                      >
                        {ui("취소")}
                      </Button>
                    </div>
                  ) : (
                    <div className="flex flex-wrap gap-2">
                      {c.reason === "REGISTRATION_REQUIRED" && (
                        <Button
                          variant="outline"
                          onClick={() => setConfirmation({ id: c.id, dismiss: false })}
                        >
                          {ui("공지 등록")}
                        </Button>
                      )}
                      <Button
                        variant="outline"
                        onClick={() => setConfirmation({ id: c.id, dismiss: true })}
                      >
                        {ui("이 예약에서 제외")}
                      </Button>
                    </div>
                  ))}
                {c.posted && <p className={hintClass}>{ui("게시일 · {0}", [c.posted])}</p>}
                {c.replaces && <p className={hintClass}>{ui("대체 개정 · {0}", [c.replaces])}</p>}
                {c.reason && <p>{ui(reasons[c.reason] ?? c.reason)}</p>}
                {Object.entries(c.prices).map(([item, p]) => (
                  <p key={item}>
                    {item} · {p.text} · {p.location}
                    {review.selected[item] === c.id && !review.reason && " · " + ui("선택됨")}
                  </p>
                ))}
              </li>
            ))}
          </ul>
        </details>
      )}
      {held && enabled && (
        <>
          {[...new Set(scope.targets.map((t) => t.item))].map((item) => {
            const options = review.candidates.filter(
              (c) => !c.reason && Object.hasOwn(c.prices, item),
            );
            if (!options.length) return null;
            return (
              <label className={fieldClass} key={item}>
                {ui("{0} 적용 공지", [item])}
                <select
                  className={selectClass}
                  value={choices[item] ?? ""}
                  onChange={(e) => setChoices({ ...choices, [item]: e.target.value })}
                >
                  <option value="">{ui("자동 판정 다시 실행")}</option>
                  {options.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.filename} · {c.revision} · {c.prices[item]?.text}
                    </option>
                  ))}
                </select>
              </label>
            );
          })}
          <Button
            disabled={action.isPending}
            onClick={() =>
              action.mutate(() =>
                apiClient.post(path + "/notice-review", {
                  version: review.version,
                  choices: Object.fromEntries(Object.entries(choices).filter(([, v]) => v)),
                }),
              )
            }
          >
            {ui("이 회차 다시 준비")}
          </Button>
        </>
      )}
      <Notice error={action.error ?? register.error} />
    </section>
  );
}

export const NoticeNavigation = createContext<((target: AttentionItem) => void) | undefined>(
  undefined,
);

export function ReturnToNotice({ room, runId }: { room: string; runId: string }) {
  const navigate = useContext(NoticeNavigation);
  const ui = useWorkspaceText();
  const action = useWorkbenchAction(() => {});
  if (!navigate) return null;
  return (
    <>
      <Button
        variant="outline"
        disabled={action.isPending}
        onClick={() =>
          action.mutate(async () => {
            const run = await apiClient.get<{ rule_id: string; created_at: string }>(
              "/workbench/" + roomPath(room) + "/monitors/runs/" + runId,
            );
            navigate({
              kind: "notice",
              room_id: room,
              room_title: null,
              rule_id: run.rule_id,
              run_id: runId,
              title: ui("공지 확인"),
              occurred_at: run.created_at,
            });
          })
        }
      >
        {ui("원래 회차 열기")}
      </Button>
      <Notice error={action.error} />
    </>
  );
}
