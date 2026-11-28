import { useWorkspaceText } from "@/lib/workspace-copy";
import { checkboxClass, type DocumentRun } from "./shared";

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
  const ui = useWorkspaceText();
  return (
    <fieldset className="rounded-card min-w-0 space-y-2 border p-3" disabled={disabled}>
      <legend className="text-body px-1 font-medium">{ui("사용할 근거 선택")}</legend>
      <div className="max-h-52 space-y-2 overflow-y-auto">
        {run.evidence.map((e) => (
          <label key={e.evidence_ref} className="text-body flex items-start gap-2">
            <input
              type="checkbox"
              className={checkboxClass}
              checked={refs.includes(e.evidence_ref)}
              onChange={(input) => {
                onChange(
                  input.target.checked
                    ? [...refs, e.evidence_ref]
                    : refs.filter((ref) => ref !== e.evidence_ref),
                );
              }}
            />
            <span className="min-w-0 wrap-anywhere whitespace-pre-wrap">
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
