"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { apiClient } from "@/lib/api-client";
import { Notice, hintClass, useWorkbenchAction, useWorkbenchData } from "./shared";

type Page = { id: string; name: string; url: string; selector: string; position: number };
type Scope = Pick<Page, "name" | "url" | "selector">;

export function SavedPages({
  form,
  onSelectPage,
}: {
  form: Scope;
  onSelectPage: (page: Page) => void;
}) {
  const ui = useWorkspaceText();
  const query = useWorkbenchData<Page[]>("pages");
  const [current, setCurrent] = useState("");
  const [position, setPosition] = useState(0);
  const action = useWorkbenchAction(query.refetch);
  const body = { name: form.name, url: form.url, selector: form.selector, position };
  const valid =
    !!form.name.trim() &&
    !!form.url.trim() &&
    !!form.selector.trim() &&
    Number.isInteger(position) &&
    position >= 0;
  return (
    <details>
      <summary className="cursor-pointer text-body">{ui("내 페이지 목록")}</summary>
      <div className="mt-2 space-y-2">
        <p className={hintClass}>{ui("저장한 주소와 읽기 범위를 다른 채팅방에서도 불러올 수 있습니다.")}</p>
        <select
          className="w-full rounded-md border p-2"
          aria-label={ui("저장한 페이지")}
          value={current}
          onChange={(e) => {
            const page = query.data?.find((p) => p.id === e.target.value);
            setCurrent(e.target.value);
            if (page) {
              onSelectPage(page);
              setPosition(page.position);
            }
          }}
        >
          <option value="">{ui("페이지 선택")}</option>
          {query.data?.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
        <label className="flex items-center gap-2 text-body">{ui("정렬 순서")}
          <input
            className="w-20 rounded border px-2"
            type="number"
            min={0}
            max={100000}
            value={position}
            onChange={(e) => setPosition(Number(e.target.value))}
          />
        </label>
        <div className="flex flex-wrap gap-1">
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={!valid || action.isPending}
            onClick={() =>
              action.mutate(async () => {
                const row = await apiClient.post<Page>("/workbench/pages", body);
                setCurrent(row.id);
              })
            }
          >{ui("새 페이지 저장")}
          </Button>
          {current && (
            <>
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={!valid || action.isPending}
                onClick={() =>
                  action.mutate(() => apiClient.put("/workbench/pages/" + current, body))
                }
              >{ui("선택한 페이지 갱신")}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={action.isPending}
                onClick={() =>
                  action.mutate(async () => {
                    await apiClient.delete("/workbench/pages/" + current);
                    setCurrent("");
                  })
                }
              >{ui("목록에서 제거")}
              </Button>
            </>
          )}
        </div>
        <Notice error={query.error ?? action.error} />
      </div>
    </details>
  );
}
