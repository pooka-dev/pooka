import type { DocumentRun } from "./shared";

export function EvidenceSelection({
  run,
  refs,
  onChange,
  disabled,
}: {
  run: DocumentRun;
  refs: string[];
  onChange: (refs: string[]) => void;
  disabled: boolean;
}) {
  return (
    <fieldset className="min-w-0 space-y-2 rounded-lg border p-3" disabled={disabled}>
      <legend className="px-1 text-sm font-medium">사용할 근거 선택</legend>
      <div className="max-h-52 space-y-2 overflow-y-auto">
        {run.evidence.map((e) => (
          <label key={e.evidence_ref} className="flex items-start gap-2 text-sm">
            <input
              type="checkbox"
              className="mt-1"
              checked={refs.includes(e.evidence_ref)}
              onChange={(input) => {
                onChange(
                  input.target.checked
                    ? [...refs, e.evidence_ref]
                    : refs.filter((ref) => ref !== e.evidence_ref),
                );
              }}
            />
            <span className="min-w-0 break-words whitespace-pre-wrap">
              <b>{e.location}</b>
              <br />
              {e.text}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
