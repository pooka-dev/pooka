"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useMutation } from "@tanstack/react-query";
import { apiClient } from "@/lib/api-client";
import type { RunChecklistItem } from "@/lib/schedule/contract";
import { Notice, checkboxClass, hintClass } from "./shared";

export function RunChecklist({
  path,
  items,
  refresh,
}: {
  path: string;
  items: RunChecklistItem[];
  refresh: () => Promise<unknown>;
}) {
  const ui = useWorkspaceText();
  const update = useMutation({
    mutationFn: ({ index, checked }: { index: number; checked: boolean }) =>
      apiClient.patch(path + "/" + index, { checked }),
    onSettled: () => refresh(),
    retry: false,
  });
  return (
    <fieldset className="space-y-1" aria-busy={update.isPending}>
      <legend className="text-body font-medium">{ui("회차 체크리스트")}</legend>
      {items.map((item, index) => (
        <label key={index} className="text-body min-h-control flex items-center gap-2">
          <input
            type="checkbox"
            className={checkboxClass}
            checked={item.checked}
            aria-disabled={update.isPending}
            onChange={(event) => {
              if (!update.isPending) update.mutate({ index, checked: event.target.checked });
            }}
          />
          <span className="wrap-anywhere">{item.label}</span>
        </label>
      ))}
      <p className={hintClass} aria-live="polite">
        {ui("{0}개 중 {1}개 완료", [items.length, items.filter((item) => item.checked).length])}
      </p>
      <p className={hintClass}>{ui("모델 호출 없음")}</p>
      <Notice error={update.error} />
    </fieldset>
  );
}
