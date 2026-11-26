import { showValue, type DocumentRun, type GroundingIssue } from "./shared";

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
  const issues = change.grounding_issues ?? [];
  const unverified =
    change.grounding === "unverified_row" || change.grounding === "unverified_column";
  if (!issues.length || !(unverified || change.grounding === "unsupported")) return null;
  return (
    <div role="status" className="space-y-1 font-medium">
      <p>{unverified ? "확인하지 못한 항목" : "검토가 필요한 이유"}</p>
      <ul className="list-disc pl-5">
        {issues.map((issue) => (
          <li key={issue}>{GROUNDING_MESSAGES[issue] ?? issue}</li>
        ))}
      </ul>
      {unverified && <p>확정 전에 원문 행과 열을 확인하세요.</p>}
    </div>
  );
}

export function VerifiedCellRow({ run, targetRef }: { run: DocumentRun; targetRef: string }) {
  const target = run.targets.find((t) => t.target_ref === targetRef);
  if (!target) return null;
  const change = run.changes.find((c) => c.target_ref === targetRef);
  return (
    <article className="space-y-2 rounded-lg border p-3 text-sm">
      <strong>
        {target.sheet} · {target.cell}
      </strong>
      <dl className="grid grid-cols-[4.5rem_1fr] gap-y-1">
        <dt className="text-muted-foreground">기준값</dt>
        <dd className="break-all">{showValue(target.expected_value)}</dd>
        {change && (
          <>
            <dt className="text-muted-foreground">변경 값</dt>
            <dd className="break-all">{showValue(change.value)}</dd>
            {change.origin && (
              <>
                <dt className="text-muted-foreground">제안 출처</dt>
                <dd>{change.origin === "user" ? "사용자 직접 입력" : "실행기 제안"}</dd>
              </>
            )}
          </>
        )}
      </dl>
      {change && <GroundingNote change={change} />}
      {change && (
        <details>
          <summary className="cursor-pointer">변경 근거 {change.evidence_refs.length}개</summary>
          {change.evidence_refs.map((ref) => {
            const e = run.evidence.find((item) => item.evidence_ref === ref);
            return (
              <blockquote key={ref} className="my-2 border-l-2 pl-3">
                <b>{e?.location ?? "원문을 찾을 수 없습니다"}</b>
                <p className="break-words whitespace-pre-wrap">{e?.text}</p>
              </blockquote>
            );
          })}
        </details>
      )}
    </article>
  );
}
