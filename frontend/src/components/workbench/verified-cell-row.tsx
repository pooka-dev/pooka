import { getFileUrl } from "@/lib/file-api";
import { useWorkspaceText } from "@/lib/workspace-copy";
import {
  disclosureClass,
  showValue,
  type DocumentRun,
  type GroundingIssue,
  type Scalar,
} from "./shared";

// One message per grounding cause. Row/column gaps draft with a warning; the rest wait for review.
export const GROUNDING_MESSAGES: Record<GroundingIssue, string> = {
  ROW_KEY_EMPTY: "공지 행의 식별 값이 비어 있어 같은 거래처 행인지 확인하지 못했습니다.",
  ROW_KEY_NOT_APPROVED:
    "이 Excel 행에 승인한 식별 값이 없어 같은 거래처 행인지 확인하지 못했습니다.",
  ROW_KEY_NO_COLUMN:
    "공지 표에서 승인한 식별 열을 찾지 못해 같은 거래처 행인지 확인하지 못했습니다.",
  ROW_KEY_STALE_BINDING:
    "승인한 행 라벨이 지금 Excel 행의 값과 달라 식별 값을 쓸 수 없습니다. 행 연결을 다시 확인하세요.",
  ROW_KEY_AMBIGUOUS_COLUMN:
    "공지 표에 승인한 식별 열과 이름이 같은 열이 둘 이상 있어 근거 행을 정할 수 없습니다.",
  ROW_KEY_MISMATCH: "근거 행의 식별 값이 대상 행과 다릅니다.",
  COLUMN_HEADER_MISSING: "근거나 대상 셀의 열 머리글이 없어 같은 항목인지 확인하지 못했습니다.",
  COLUMN_HEADER_MISMATCH: "근거의 열 머리글이 대상 셀의 항목과 다릅니다.",
  COLUMN_HEADER_AMBIGUOUS:
    "공지에 대상 항목과 같은 머리글의 열이나 표가 둘 이상 있어(예: 변경 전·변경 후) 근거 열을 정할 수 없습니다.",
  ROW_KEY_AMBIGUOUS_RECORD:
    "공지 표의 여러 행이 같은 식별 값을 써서(예: 변경 전·변경 후 행) 근거 행을 정할 수 없습니다.",
  COLUMN_LAYOUT_UNCLEAR:
    "공지 표의 배치(세로 항목표, 비교표, 표 안의 표 등)를 확인하지 못해 근거 셀의 항목을 정할 수 없습니다.",
};
export const ROW_KEY_UNBOUND_MESSAGE =
  "승인한 식별 열이 없어 근거가 같은 거래처 행인지 비교하지 않습니다. 확정 전에 원문 행을 확인하세요.";

function GroundingNote({ change }: { change: DocumentRun["changes"][number] }) {
  const ui = useWorkspaceText();
  const issues = change.grounding_issues ?? [];
  const unverified =
    change.grounding === "unverified_row" || change.grounding === "unverified_column";
  if (!issues.length || !(unverified || change.grounding === "unsupported")) return null;
  return (
    <div role="status" className="text-status-warning space-y-1 font-medium">
      <p>{unverified ? ui("확인하지 못한 항목") : ui("검토가 필요한 이유")}</p>
      <ul className="list-disc pl-5">
        {issues.map((issue) => (
          <li key={issue}>{ui(GROUNDING_MESSAGES[issue] ?? issue)}</li>
        ))}
      </ul>
      {unverified && <p>{ui("확정 전에 원문 행과 열을 확인하세요.")}</p>}
    </div>
  );
}

function CellValue({ value }: { value: Scalar }) {
  const ui = useWorkspaceText();
  const type =
    typeof value === "string"
      ? value === ""
        ? ui("빈 문자열")
        : ui("문자열")
      : typeof value === "number"
        ? ui("숫자")
        : typeof value === "boolean"
          ? ui("참/거짓")
          : null;
  return (
    <dd className="flex min-w-0 flex-wrap items-baseline gap-x-2 gap-y-1">
      <span className="font-mono wrap-anywhere tabular-nums">{value === null ? ui("빈 셀") : showValue(value)}</span>
      {type && <span className="text-meta text-muted-foreground">{type}</span>}
    </dd>
  );
}

export function VerifiedCellRow({ run, targetRef }: { run: DocumentRun; targetRef: string }) {
  const ui = useWorkspaceText();
  const target = run.targets.find((t) => t.target_ref === targetRef);
  if (!target) return null;
  const change = run.changes.find((c) => c.target_ref === targetRef);
  return (
    <article className="text-body rounded-card min-w-0 space-y-2 border p-3">
      <strong className="block font-semibold wrap-anywhere">
        {target.sheet} · {target.cell}
      </strong>
      <dl className="grid grid-cols-[max-content_minmax(0,1fr)] gap-x-2 gap-y-1">
        <dt className="text-muted-foreground">{ui("기준값")}</dt>
        <CellValue value={target.expected_value} />
        {change && (
          <>
            <dt className="text-muted-foreground">{ui("변경 값")}</dt>
            <CellValue value={change.value} />
            {change.origin && (
              <>
                <dt className="text-muted-foreground">{ui("제안 출처")}</dt>
                <dd>{change.origin === "notice" ? ui("예약 공지") : change.origin === "user" ? ui("사용자 직접 수정") : ui("실행기 제안")}</dd>
              </>
            )}
          </>
        )}
      </dl>
      {change && <GroundingNote change={change} />}
      {change && (
        <details>
          <summary className={disclosureClass}>{ui("변경 근거 {0}개", [change.evidence_refs.length])}</summary>
          {change.evidence_refs.map((ref) => {
            const e = run.evidence.find((item) => item.evidence_ref === ref);
            return (
              <blockquote key={ref} className="border-border my-2 border-l-2 pl-3 wrap-anywhere">
                <p className="text-meta font-semibold">
                  {e?.location ?? ui("원문을 찾을 수 없습니다")}
                </p>
                {e?.notice_source && <p>{e.notice_source.origin} · {e.notice_source.vendor} · {e.notice_source.item} · {e.notice_source.revision} · <a href={getFileUrl(e.notice_source.id)+"?disposition=attachment"} download className="text-link underline">{ui("원본 다운로드")}</a></p>}
                <p className="wrap-anywhere whitespace-pre-wrap">{e?.text}</p>
              </blockquote>
            );
          })}
        </details>
      )}
    </article>
  );
}
