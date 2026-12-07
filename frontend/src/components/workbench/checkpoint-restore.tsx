"use client";

import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { useWorkspaceText } from "@/lib/workspace-copy";
import {
  Notice, hintClass, showValue, useWorkbenchAction, useWorkbenchData, type DocumentRun, type Scalar,
} from "./shared";

type Preview = {
  base_version_id: string;
  edit_revision_id: string | null;
  cells: { sheet: string; cell: string; current_value: Scalar; restored_value: Scalar }[];
  truncated: boolean;
};

export function CheckpointRestore({ path, version, current, disabled, restore, refresh }: {
  path: string;
  version: DocumentRun;
  current: DocumentRun;
  disabled: boolean;
  restore: (baseVersion: string, editRevision: string | null) => Promise<void>;
  refresh: () => Promise<unknown>;
}) {
  const ui = useWorkspaceText();
  const [open, setOpen] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const preview = useWorkbenchData<Preview>(path.replace(/^\/workbench\//, "") + "/restore-preview", false, open);
  const action = useWorkbenchAction(refresh);
  const changeOpen = (next: boolean) => {
    setOpen(next);
    action.reset();
    requestAnimationFrame(() => (next ? heading.current : trigger.current)?.focus());
  };
  const data = preview.data;
  const stale = data && data.base_version_id !== current.draft_file_id;
  const value = (input: Scalar) => input === null ? ui("빈 셀") : input === "" ? ui("빈 문자열") : showValue(input);
  return (
    <div className="space-y-2">
      <Button ref={trigger} hidden={open} size="decision" type="button" variant="outline"
        disabled={disabled} onClick={() => changeOpen(true)}>{ui("복원할 변경 비교")}</Button>
      {open && <section className="border-workspace-divider min-w-0 space-y-3 rounded-md border p-3">
        <h3 ref={heading} tabIndex={-1} className="text-body font-semibold">{ui("현재 확정본과 복원할 버전")}</h3>
        <p className={hintClass}>{current.draft_file_id?.slice(0, 8)} → {version.draft_file_id?.slice(0, 8)}</p>
        {preview.isFetching && <p role="status">{ui("기록을 불러오고 있습니다…")}</p>}
        <Notice error={preview.error ?? action.error} />
        {stale && <p role="status">{ui("확정본이 변경됐습니다. 비교를 다시 불러오세요.")}</p>}
        {(stale || preview.error || action.error) && (
          <Button size="sm" variant="outline" disabled={preview.isFetching || action.isPending} onClick={() => {
            action.reset();
            void Promise.all([refresh(), preview.refetch()]);
          }}>{ui("비교 다시 불러오기")}</Button>
        )}
        {data && <>
          {data.edit_revision_id && <p role="status">{ui("복원하면 저장된 편집 초안이 현재 문서에서 분리됩니다. 초안은 작업 기록에 남습니다.")}</p>}
          {!data.cells.length && <p className={hintClass}>{ui("비교할 셀 값 변경이 없습니다.")}</p>}
          <ul className="text-body space-y-2">
            {data.cells.map((cell) => <li key={cell.sheet + ":" + cell.cell} className="min-w-0 space-y-1 rounded-md border p-2 wrap-anywhere">
              <strong>{cell.sheet} · {cell.cell}</strong>
              <dl className="grid grid-cols-[max-content_minmax(0,1fr)] gap-x-3">
                <dt>{ui("현재 값")}</dt><dd>{value(cell.current_value)}</dd>
                <dt>{ui("복원 후")}</dt><dd>{value(cell.restored_value)}</dd>
              </dl>
            </li>)}
          </ul>
          {data.truncated && <p role="status">{ui("표시한 셀 외의 변경도 있을 수 있습니다. 복원하면 선택한 버전 전체를 새 확정본으로 저장합니다.")}</p>}
        </>}
        <div className="flex flex-wrap gap-2">
          <Button size="decision" variant="outline" disabled={action.isPending} onClick={() => changeOpen(false)}>{ui("Cancel")}</Button>
          <Button size="decision" disabled={!data || stale || disabled || preview.isFetching || !!preview.error || action.isPending}
            onClick={() => data && action.mutate(() => restore(data.base_version_id, data.edit_revision_id))}>{ui("이 버전 복원")}</Button>
        </div>
      </section>}
    </div>
  );
}
