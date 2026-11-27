"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useId } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { disclosureClass, fieldClass, hintClass } from "./shared";

type RowApproval = { sheet: string; cell: string; label: string; entityId: string };
export type EntityBindingDraft = { sourceColumn: string; rows: RowApproval[] };

export const emptyEntityBinding: EntityBindingDraft = { sourceColumn: "", rows: [] };

export function entityBindingPayload(
  draft: EntityBindingDraft,
  targets: { sheet: string; cell: string }[],
) {
  const sourceColumn = draft.sourceColumn.trim();
  if (!sourceColumn && !draft.rows.length) return undefined;
  if (!sourceColumn || !draft.rows.length)
    throw new Error("근거의 식별 열 이름과 연결할 행을 입력하세요.");

  const targetRows = new Set(
    targets.map(({ sheet, cell }) => JSON.stringify([sheet, cell.replace(/^[A-Z]+/, "")])),
  );
  const approved = new Set<string>();
  const rows = draft.rows.map((row) => {
    const cell = row.cell.trim().toUpperCase();
    const sheet = row.sheet.trim();
    const label = row.label.trim();
    const entityId = row.entityId.trim();
    if (!sheet || !/^[A-Z]{1,3}[1-9][0-9]{0,6}$/.test(cell) || !label || !entityId)
      throw new Error("연결할 행의 시트, 식별 셀, 현재 셀 값, 근거 식별 값을 모두 입력하세요.");
    const key = JSON.stringify([sheet, cell.replace(/^[A-Z]+/, "")]);
    if (!targetRows.has(key))
      throw new Error("수정할 셀과 같은 행에 있는 식별 셀을 입력하세요.");
    if (approved.has(key))
      throw new Error("같은 행에는 식별 셀을 하나만 연결할 수 있습니다.");
    approved.add(key);
    return { sheet, cell, label, entity_id: entityId };
  });
  return { source_id_column: sourceColumn, rows };
}

export function EntityBindingFields({
  draft,
  sheet,
  disabled,
  onChange,
}: {
  draft: EntityBindingDraft;
  sheet: string;
  disabled: boolean;
  onChange: (value: EntityBindingDraft) => void;
}) {
  const ui = useWorkspaceText();
  const fieldId = useId();
  return (
    <details>
      <summary className={disclosureClass}>{ui("식별 열 연결")}</summary>
      <fieldset className="mt-2 space-y-3" disabled={disabled}>
        <p className={hintClass}>{ui("근거 자료와 Excel에서 어느 행이 같은 대상을 뜻하는지 연결합니다.")}</p>
        <label htmlFor={fieldId + "-source"} className={fieldClass}>{ui("근거 자료의 식별 열 이름")}
          <Input
            id={fieldId + "-source"}
            value={draft.sourceColumn}
            maxLength={64}
            placeholder={ui("거래처 코드")}
            onChange={(event) => onChange({ ...draft, sourceColumn: event.target.value })}
          />
        </label>
        {draft.rows.map((row, index) => (
          <fieldset key={index} className="space-y-2">
            <legend className={hintClass}>{ui("연결")} {index + 1}</legend>
            <div className="grid gap-2 sm:grid-cols-2">
              {([
                ["sheet", ui("식별 셀의 시트"), 31, ui("현황")],
                ["cell", ui("식별 셀 주소"), 10, "A4"],
                ["label", ui("현재 셀 값"), 255, ui("가상거래처")],
                ["entityId", ui("근거의 식별 값"), 128, "V-001"],
              ] as const).map(([key, label, limit, placeholder]) => (
                <label key={key} htmlFor={fieldId + index + key} className={fieldClass}>
                  {label}
                  <Input
                    id={fieldId + index + key}
                    value={row[key]}
                    maxLength={limit}
                    placeholder={placeholder}
                    onChange={(event) => {
                      const value = event.target.value;
                      onChange({
                        ...draft,
                        rows: draft.rows.map((entry, i) =>
                          i === index ? { ...entry, [key]: value } : entry,
                        ),
                      });
                    }}
                  />
                </label>
              ))}
            </div>
          </fieldset>
        ))}
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={draft.rows.length >= 32}
            onClick={() => onChange({
              ...draft,
              rows: [...draft.rows, { sheet, cell: "", label: "", entityId: "" }],
            })}
          >{ui("연결할 행 추가")}
          </Button>
          {draft.rows.length > 0 && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => onChange({ ...draft, rows: draft.rows.slice(0, -1) })}
            >{ui("마지막 연결 제거")}
            </Button>
          )}
        </div>
      </fieldset>
    </details>
  );
}
