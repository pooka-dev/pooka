"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useId, useState } from "react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { apiClient } from "@/lib/api-client";
import {
  Notice,
  fieldClass,
  hintClass,
  sectionClass,
  selectClass,
  useWorkbenchAction,
  useWorkbenchData,
} from "./shared";

export interface WorkAlias {
  alias: string;
  canonical: string;
  kind: string;
}

export function AliasPanel({
  roomId,
  onUseOnce,
  onRoomChange,
  workbookValues = [],
}: {
  roomId: string;
  onRoomChange?: () => void;
  onUseOnce?: (choice: WorkAlias) => void;
  workbookValues?: string[];
}) {
  const ui = useWorkspaceText();
  const path = "runtime/rooms/" + roomId + "/aliases";
  const query = useWorkbenchData<WorkAlias[]>(path);
  const [alias, setAlias] = useState("");
  const [canonical, setCanonical] = useState("");
  const [kind, setKind] = useState("ORG");
  const [masters, setMasters] = useState("");
  const [suggestion, setSuggestion] = useState<{ key: string; options: [string, number][] }>();
  const searchKey = JSON.stringify([alias, kind, masters, workbookValues]);
  const choice = { alias: alias.trim(), canonical: canonical.trim(), kind };
  const candidates = suggestion?.key === searchKey ? suggestion.options : undefined;
  const lookup = useWorkbenchAction(() => {});
  const formId = useId();
  const action = useWorkbenchAction(async () => {
    await query.refetch();
    onRoomChange?.();
  });
  return (
    <section className={sectionClass}>
      <h3 className="text-body font-semibold">{ui("이 방의 별칭")}</h3>
      <p className={hintClass}>{ui("같은 거래처나 담당자를 가리키는 두 표기를 등록하면 이 방의 다음 문서 작업에도 적용됩니다.")}
      </p>
      <Notice error={action.error ?? query.error} />
      {query.data && (
        <ul className="divide-y">
          {query.data.map((a) => (
            <li key={a.alias} className="flex items-center justify-between gap-2 py-1 text-body">
              <span className="break-all">
                {a.alias} → {a.canonical}
              </span>
              <Button
                size="sm"
                variant="ghost"
                aria-label={a.alias + (" " + ui("별칭 삭제") + "")}
                disabled={action.isPending}
                onClick={() =>
                  action.mutate(() =>
                    apiClient.delete("/workbench/" + path, { body: { alias: a.alias } }),
                  )
                }
              >{ui("삭제")}
              </Button>
            </li>
          ))}
        </ul>
      )}
      <form
        className="grid gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          action.mutate(async () => {
            await apiClient.put("/workbench/" + path, {
              alias: alias.trim(),
              canonical: canonical.trim(),
              kind,
            });
            setAlias("");
            setCanonical("");
          });
        }}
      >
        <label className={fieldClass}>{ui("분류")}
          <select className={selectClass} value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="ORG">{ui("거래처·기관")}</option>
            <option value="PER">{ui("담당자")}</option>
            <option value="ADDR">{ui("주소")}</option>
            <option value="TERM">{ui("내부 용어")}</option>
          </select>
        </label>
        <div className="grid grid-cols-2 gap-2">
          <label htmlFor={formId + "-alias"} className={fieldClass}>{ui("별칭")}
            <Input
              id={formId + "-alias"}
              required
              value={alias}
              onChange={(e) => setAlias(e.target.value)}
            />
          </label>
          <label htmlFor={formId + "-canonical"} className={fieldClass}>{ui("기준 표기")}
            <Input
              id={formId + "-canonical"}
              required
              value={canonical}
              onChange={(e) => setCanonical(e.target.value)}
            />
          </label>
        </div>
        <details>
          <summary className="cursor-pointer text-body">{ui("유사한 기준 표기 찾기")}</summary>
          <label className={fieldClass}>{ui("기준표 후보 (한 줄에 한 개)")}
            <textarea
              className={selectClass}
              value={masters}
              onChange={(e) => setMasters(e.target.value)}
            />
          </label>
          {workbookValues.length > 0 && (
            <p className={hintClass}>{ui("선택한 Excel 셀의 기존 문자 값도 후보에 포함합니다.")}</p>
          )}
          <Button
            type="button"
            size="sm"
            variant="outline"
            className="mt-2"
            disabled={!alias.trim() || lookup.isPending}
            onClick={() =>
              lookup.mutate(async () => {
                const names = Array.from(
                  new Set([
                    ...workbookValues,
                    ...masters
                      .split(/\r?\n/)
                      .map((v) => v.trim())
                      .filter(Boolean),
                    ...(query.data ?? []).filter((a) => a.kind === kind).map((a) => a.canonical),
                  ]),
                );
                if (!names.length || names.length > 512)
                  throw new Error("비교할 기준 표기를 1~512개 입력해 주세요.");
                const options = await apiClient.post<[string, number][]>(
                  "/workbench/runtime/rooms/" + roomId + "/alias-candidates",
                  { text: alias.trim(), kind, masters: names },
                );
                setSuggestion({ key: searchKey, options });
              })
            }
          >{ui("로컬에서 후보 비교")}
          </Button>
          <Notice error={lookup.error} />
          {candidates && (
            <ul className="space-y-1 pt-2" aria-live="polite">
              {candidates.length === 0 ? (
                <li className={hintClass}>{ui("검토할 후보가 없습니다.")}</li>
              ) : (
                candidates.map(([name, score]) => (
                  <li key={name} className="flex items-center gap-2 text-body">
                    <span className="mr-auto">
                      {ui("{0} · 유사도 {1}", [name, score])}
                    </span>
                    <Button
                      size="sm"
                      variant="ghost"
                      type="button"
                      onClick={() => setCanonical(name)}
                    >{ui("기준으로 선택")}
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      type="button"
                      onClick={() =>
                        setSuggestion({
                          key: searchKey,
                          options: candidates.filter(([v]) => v !== name),
                        })
                      }
                    >{ui("별개")}
                    </Button>
                  </li>
                ))
              )}
            </ul>
          )}
        </details>
        {onUseOnce && (
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={!choice.alias || !choice.canonical || action.isPending}
            onClick={() => {
              onUseOnce(choice);
              setAlias("");
              setCanonical("");
            }}
          >{ui("이번 작업에만 적용")}
          </Button>
        )}
        <Button
          type="submit"
          size="sm"
          variant="outline"
          disabled={!alias.trim() || !canonical.trim() || action.isPending}
        >{ui("이 방에 같은 대상으로 저장")}
        </Button>
      </form>
    </section>
  );
}
