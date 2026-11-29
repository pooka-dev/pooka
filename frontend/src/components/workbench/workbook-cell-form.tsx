"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { EditorView } from "@/api/document-editor";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { fieldClass, selectClass, type Scalar } from "./shared";
import type { GridHandle } from "./workbook-grid";

export function WorkbookCellForm({ workbook, grid, disabled, onError, onUnappliedChange }: {
  workbook: EditorView;
  grid: GridHandle;
  disabled: boolean;
  onError: (error: Error) => void;
  onUnappliedChange: (dirty: boolean) => void;
}) {
  const ui = useWorkspaceText();
  const [sheet, setSheet] = useState(workbook.sheets[0]?.name ?? "");
  const [address, setAddress] = useState("");
  const [value, setValue] = useState("");
  const [kind, setKind] = useState("string");
  const selected = workbook.sheets.find((item) => item.name === sheet)?.cells
    .find((cell) => cell.address === address.trim().toUpperCase());

  useEffect(() => {
    onUnappliedChange(false);
    if (!selected) return;
    const current = grid.read(sheet, selected.address);
    setValue(current === null ? "" : String(current));
    setKind(current === null ? "null" : typeof current);
  }, [grid, selected, sheet, onUnappliedChange]);

  function changeValue(next: string) {
    setValue(next);
    onUnappliedChange(true);
  }

  function apply() {
    if (!selected?.editable) return;
    let next: Scalar = value;
    if (kind === "null") next = null;
    if (kind === "boolean") next = value === "true";
    if (kind === "number") {
      next = Number(value);
      if (!value.trim() || !Number.isFinite(next) || (Number.isInteger(next) && !Number.isSafeInteger(next))) {
        onError(new Error(ui("유효한 숫자를 입력해 주세요.")));
        return;
      }
    }
    grid.write(sheet, selected.address, next);
    onUnappliedChange(false);
  }

  return (
    <details className="text-body">
      <summary className="cursor-pointer">{ui("셀 주소로 읽고 편집")}</summary>
      <fieldset disabled={disabled} className="mt-2 grid gap-2 sm:grid-cols-2">
        <label className={fieldClass}>{ui("시트 이름")}
          <select className={selectClass} value={sheet} onChange={(event) => setSheet(event.target.value)}>
            {workbook.sheets.map((item) => <option key={item.name} value={item.name}>{item.name}</option>)}
          </select>
        </label>
        <label className={fieldClass}>{ui("셀 주소")}
          <Input placeholder="B4" maxLength={10} value={address} onChange={(event) => setAddress(event.target.value)} />
        </label>
        {selected && <>
          <label className={fieldClass}>{ui("자료형")}
            <select className={selectClass} value={kind} disabled={!selected.editable}
              onChange={(event) => { setKind(event.target.value); changeValue(event.target.value === "boolean" ? "true" : ""); }}>
              <option value="string">{ui("문자열")}</option>
              <option value="number">{ui("숫자")}</option>
              <option value="boolean">{ui("참/거짓")}</option>
              <option value="null">{ui("빈 셀")}</option>
            </select>
          </label>
          <label className={fieldClass}>{ui("셀 값")}
            {kind === "boolean" ? (
              <select className={selectClass} value={value} disabled={!selected.editable}
                onChange={(event) => changeValue(event.target.value)}>
                <option value="true">{ui("참")}</option><option value="false">{ui("거짓")}</option>
              </select>
            ) : <Input value={value} readOnly={!selected.editable || kind === "null"} onChange={(event) => changeValue(event.target.value)} />}
          </label>
          <Button type="button" variant="outline" disabled={!selected.editable} onClick={apply}>{ui("셀 값 적용")}</Button>
        </>}
      </fieldset>
    </details>
  );
}
