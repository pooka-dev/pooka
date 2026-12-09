"use client";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { useId, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { apiClient } from "@/lib/api-client";
import { EvidenceSelection } from "./evidence-selection";
import {
  fieldClass,
  selectClass,
  Notice,
  disclosureClass,
  useWorkbenchAction,
  type DocumentRun,
  type Scalar,
} from "./shared";

type Kind = "string" | "number" | "boolean" | "null";
function parseScalar(kind: Kind, raw: string): Scalar {
  if (kind === "null") return null;
  if (kind === "boolean") return raw === "true";
  if (kind === "number") {
    const n = Number(raw);
    if (!raw.trim() || !Number.isFinite(n) || (Number.isInteger(n) && !Number.isSafeInteger(n)))
      throw new Error("유효한 숫자를 입력해 주세요. 긴 식별 번호는 문자로 입력하세요.");
    return n;
  }
  return raw;
}

interface EditorProps {
  run: DocumentRun;
  path: string;
  refs?: string[];
  complete: (result: DocumentRun) => void;
  disabled?: boolean;
  onSaving?: (saving: boolean) => void;
}
function CellForm({
  run, path, refs, complete, disabled, onSaving, targetRef,
}: EditorProps & { targetRef: string }) {
  const ui = useWorkspaceText();
  const formId = useId();
  const prior = run.changes.find((c) => c.target_ref === targetRef);
  const [kind, setKind] = useState<Kind>(
    prior ? (prior.value === null ? "null" : (typeof prior.value as Kind)) : "string",
  );
  const [raw, setRaw] = useState(prior ? String(prior.value ?? "") : "");
  const [sources, setSources] = useState(prior?.evidence_refs ?? []);
  const selected = refs ?? sources;
  const action = useWorkbenchAction(() => {});
  const initialRaw = prior ? String(prior.value ?? "") : "";
  const initialKind: Kind = prior
    ? prior.value === null
      ? "null"
      : (typeof prior.value as Kind)
    : "string";
  const dirty = raw !== initialRaw || kind !== initialKind || action.isPending;
  return (
    <form
      data-unsaved-draft={dirty || undefined}
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (disabled || action.isPending) return;
        onSaving?.(true);
        action.mutate(async () => {
          try {
            const edited = {
              op: "set_cell_value",
              target_ref: targetRef,
              value: parseScalar(kind, raw),
              evidence_refs: selected,
              basis: prior?.basis ?? "direct",
            };
            const changes = prior
              ? run.changes.map((c) =>
                  c.target_ref === targetRef
                    ? edited
                    : {
                        op: "set_cell_value",
                        target_ref: c.target_ref,
                        value: c.value,
                        evidence_refs: c.evidence_refs,
                        basis: c.basis ?? "direct",
                      },
                )
              : [edited];
            const result = await apiClient.post<DocumentRun>(
              path + (prior ? "/correct" : "/propose"),
              { schema_version: 1, changes },
            );
            complete(result);
          } finally {
            onSaving?.(false);
          }
        });
      }}
    >
      {!refs && (
        <EvidenceSelection
          run={run}
          refs={sources}
          onChange={setSources}
          disabled={action.isPending}
        />
      )}
      <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,7rem),1fr))] gap-2">
        <label className={fieldClass}>{ui("자료형")}
          <select
            className={selectClass}
            value={kind}
            onChange={(e) => {
              const k = e.target.value as Kind;
              setKind(k);
              setRaw(k === "boolean" ? "true" : "");
            }}
          >
            <option value="string">{ui("문자")}</option>
            <option value="number">{ui("숫자")}</option>
            <option value="boolean">{ui("참·거짓")}</option>
            <option value="null">{ui("빈 셀")}</option>
          </select>
        </label>
        {kind === "boolean" ? (
          <label className={fieldClass}>{ui("새 값")}
            <select className={selectClass} value={raw} onChange={(e) => setRaw(e.target.value)}>
              <option value="true">{ui("참")}</option>
              <option value="false">{ui("거짓")}</option>
            </select>
          </label>
        ) : (
          kind !== "null" && (
            <label htmlFor={formId + "-0"} className={fieldClass}>{ui("새 값")}
              <Input
                id={formId + "-0"}
                type={kind === "number" ? "number" : "text"}
                required={kind === "number"}
                step="any"
                value={raw}
                onChange={(e) => setRaw(e.target.value)}
              />
            </label>
          )
        )}
      </div>

      <Button
        variant="outline"
        type="submit"
        size="sm"
        disabled={disabled || !selected.length || selected.length > 16 || action.isPending}
      >
        {prior ? ui("정정한 새 초안 저장") : ui("로컬 초안 생성")}
      </Button>
      <Notice error={action.error} />
    </form>
  );
}

export function ManualChange(props: EditorProps) {
  const ui = useWorkspaceText();
  const correcting = props.refs === undefined;
  const targets = props.run.targets.filter(
    (t) => !correcting || props.run.changes.some((c) => c.target_ref === t.target_ref),
  );
  const [targetRef, setTargetRef] = useState(targets[0]?.target_ref ?? "");
  if (!targetRef) return null;
  return (
    <details>
      <summary className={disclosureClass}>
        {correcting ? ui("변경 값 정정") : ui("변경 값 직접 입력")}
      </summary>
      <div className="mt-3 space-y-3">
        {targets.length > 1 && (
          <label className={fieldClass}>{ui("수정할 셀")}
            <select
              className={selectClass}
              disabled={props.disabled}
              value={targetRef}
              onChange={(e) => setTargetRef(e.target.value)}
            >
              {targets.map((t) => (
                <option key={t.target_ref} value={t.target_ref}>
                  {t.sheet}!{t.cell}
                </option>
              ))}
            </select>
          </label>
        )}
        <CellForm key={targetRef} {...props} targetRef={targetRef} />
      </div>
    </details>
  );
}
