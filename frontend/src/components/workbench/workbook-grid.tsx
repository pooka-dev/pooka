"use client";

import { useEffect, useRef } from "react";
import { SetRangeValuesMutation, UniverSheetsCorePreset } from "@univerjs/preset-sheets-core";
import en from "@univerjs/preset-sheets-core/locales/en-US";
import ko from "@univerjs/preset-sheets-core/locales/ko-KR";
import { createUniver, LocaleType, mergeLocales } from "@univerjs/presets";
import "@univerjs/preset-sheets-core/lib/index.css";
import type { EditorValue, EditorView } from "@/api/document-editor";
import { useWorkspaceLanguage, useWorkspaceText } from "@/lib/workspace-copy";

type SheetCell = { v?: string | number | boolean | null | void; t?: number | null | void; f?: string | null | void };
type Cells = Record<number, Record<number, SheetCell>>;
export type EditorSelection = { sheet: string; cell: string };
export type GridHandle = {
  changes: () => EditorValue[];
  selection: () => EditorSelection | undefined;
  read: (sheet: string, address: string) => EditorValue["value"];
  write: (sheet: string, address: string, value: EditorValue["value"]) => void;
};

function cellData(value: EditorValue["value"]): { v: string | number | null; t?: 1 | 2 | 3 } {
  if (value === null) return { v: null };
  if (typeof value === "boolean") return { v: value ? 1 : 0, t: 3 };
  return { v: value, t: typeof value === "number" ? 2 : 1 };
}

function cellValue(cell?: SheetCell): EditorValue["value"] {
  const value = cell?.v ?? null;
  return cell?.t === 3 && value !== null ? Boolean(value) : value;
}

export default function WorkbookGrid({
  workbook,
  onReady,
  onDirty,
  onError,
  onEditing,
}: {
  workbook: EditorView;
  onReady: (handle: GridHandle | undefined) => void;
  onDirty: () => void;
  onError: (error: Error) => void;
  onEditing: (editing: boolean) => void;
}) {
  const root = useRef<HTMLDivElement>(null);
  const language = useWorkspaceLanguage();
  const ui = useWorkspaceText();
  const callbacks = useRef({ onReady, onDirty, onError, onEditing, ui });
  callbacks.current = { onReady, onDirty, onError, onEditing, ui };

  useEffect(() => {
    if (!root.current) return;
    const locale = language === "ko" ? LocaleType.KO_KR : LocaleType.EN_US;
    const locals = locale === LocaleType.KO_KR ? ko : en;
    const { univer, univerAPI } = createUniver({
      locale,
      locales: { [locale]: mergeLocales(locals) },
      presets: [UniverSheetsCorePreset({
        container: root.current,
        header: false,
        toolbar: false,
      })],
    });
    const edits = new Map(workbook.edits.map((change) => [JSON.stringify([change.sheet, change.cell]), change]));
    const order: string[] = [];
    const sheets: Record<string, { id: string; name: string; rowCount: number; columnCount: number; cellData: Cells }> = {};
    workbook.sheets.forEach((sheet, index) => {
      const id = `sheet-${index}`;
      order.push(id);
      const grid: Cells = {};
      let rowCount = 40;
      let columnCount = 12;
      for (const cell of sheet.cells) {
        const row = grid[cell.row - 1] ??= {};
        const edit = edits.get(JSON.stringify([sheet.name, cell.address]));
        row[cell.column - 1] = cellData(edit ? edit.value : cell.value);
        rowCount = Math.max(rowCount, cell.row);
        columnCount = Math.max(columnCount, cell.column);
      }
      sheets[id] = { id, name: sheet.name, rowCount, columnCount, cellData: grid };
    });
    const appearance = document.documentElement;
    const syncTheme = () => univerAPI.toggleDarkMode(appearance.classList.contains("dark"));
    syncTheme();
    const themeObserver = new MutationObserver(syncTheme);
    themeObserver.observe(appearance, { attributes: true, attributeFilter: ["class"] });
    const book = univerAPI.createWorkbook({ id: "workbook", name: workbook.filename, sheetOrder: order, sheets });
    const guard = univerAPI.addEvent(univerAPI.Event.BeforeCommandExecute, (event) => {
      if (event.id !== SetRangeValuesMutation.id || !event.params?.cellValue) return;
      const grid = event.params.cellValue as Cells;
      if (Object.values(grid).some((row) => Object.values(row).some((cell) => cell?.f))) {
        event.cancel = true;
        callbacks.current.onError(new Error(callbacks.current.ui("이 편집기에서는 기존 셀의 값만 저장할 수 있습니다.")));
      }
    });
    const started = univerAPI.addEvent(univerAPI.Event.SheetEditStarted, () => {
      callbacks.current.onEditing(true);
    });
    const ended = univerAPI.addEvent(univerAPI.Event.SheetEditEnded, () => {
      callbacks.current.onEditing(false);
    });
    const subscription = univerAPI.addEvent(univerAPI.Event.SheetValueChanged, () => {
      callbacks.current.onDirty();
    });
    callbacks.current.onReady({
      read: (sheet, address) => cellValue(book.getSheetByName(sheet)?.getRange(address).getCellData() ?? undefined),
      write: (sheet, address, value) => {
        book.getSheetByName(sheet)?.getRange(address).setValue(cellData(value));
      },
      changes: () => {
        const current = book.save();
        const changes: EditorValue[] = [];
        workbook.sheets.forEach((sheet, index) => {
          const id = order[index];
          const actual = id ? current.sheets[id] : undefined;
          if (!actual || actual.name !== sheet.name || current.sheetOrder.length !== order.length) {
            throw new Error(callbacks.current.ui("이 편집기에서는 기존 셀의 값만 저장할 수 있습니다."));
          }
          const baseline = new Map(sheet.cells.map((cell) => [`${cell.row - 1},${cell.column - 1}`, cell]));
          Object.entries((actual.cellData ?? {}) as Cells).forEach(([row, cells]) => {
            Object.entries(cells).forEach(([column, value]) => {
              if (value.f || (!baseline.has(`${row},${column}`) && cellValue(value) !== null)) {
                throw new Error(callbacks.current.ui("이 편집기에서는 기존 셀의 값만 저장할 수 있습니다."));
              }
            });
          });
          for (const cell of sheet.cells) {
            const value = cellValue(actual.cellData?.[cell.row - 1]?.[cell.column - 1] ?? undefined);
            if (value === cell.value) continue;
            if (!cell.editable) throw new Error(callbacks.current.ui("이 편집기에서는 기존 셀의 값만 저장할 수 있습니다."));
            changes.push({ sheet: sheet.name, cell: cell.address, value });
          }
        });
        return changes;
      },
      selection: () => {
        const sheet = book.getActiveSheet();
        const range = sheet.getActiveRange();
        const cell = range?.getA1Notation();
        return cell && !cell.includes(":") ? { sheet: sheet.getSheetName(), cell } : undefined;
      },
    });
    return () => {
      callbacks.current.onReady(undefined);
      themeObserver.disconnect();
      started.dispose();
      ended.dispose();
      guard.dispose();
      subscription.dispose();
      univer.dispose();
    };
  }, [workbook, language]);

  return <div ref={root} data-testid="workbook-grid" className="h-[28rem] min-w-0 overflow-hidden border" />;
}
