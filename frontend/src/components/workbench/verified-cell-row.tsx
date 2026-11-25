import { showValue, type DocumentRun } from "./shared";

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
