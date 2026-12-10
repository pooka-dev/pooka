"use client";

import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { apiClient } from "@/lib/api-client";
import type { FixedNoticeCell, NoticeScope, RoomSource } from "@/lib/schedule/contract";
import { useWorkspaceText } from "@/lib/workspace-copy";
import {
  emptyNoticeScope,
  noticeFiles,
  NoticeUpload,
  NoticeScopeFields,
  NoticeScopeSummary,
} from "./notice-scope";
import {
  Notice,
  fieldClass,
  hintClass,
  selectClass,
  useWorkbenchAction,
  useWorkbenchData,
} from "./shared";

interface Props {
  room: string;
  roomRules: ReadonlyArray<{
    name: string;
    task?: {
      source_id?: string | null;
      change?: FixedNoticeCell | null;
      notice_scope?: NoticeScope;
    } | null;
  }>;
  path: string;
  scope?: NoticeScope;
  fixed?: FixedNoticeCell | null;
  fixedSource?: string | null;
  timezone: string;
  refresh: () => Promise<unknown>;
}

export function NoticeManagement({
  room,
  roomRules,
  path,
  scope,
  fixed,
  fixedSource,
  timezone,
  refresh,
}: Props) {
  const ui = useWorkspaceText();
  const roomPath = path.slice("/workbench/".length, path.lastIndexOf("/"));
  const sources = useWorkbenchData<RoomSource[]>(roomPath + "/task-sources");
  const files = sources.data ?? [];
  const [draft, setDraft] = useState<NoticeScope>(() =>
    fixed
      ? {
          ...emptyNoticeScope(),
          workbook_id: fixed.workbook_id,
          targets: [{ item: "", sheet: fixed.sheet, cell: fixed.cell }],
        }
      : emptyNoticeScope(),
  );
  const [preview, setPreview] = useState(false);
  const previewHeading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (preview) previewHeading.current?.focus();
  }, [preview]);
  const [changes, setChanges] = useState<Record<string, string>>({});
  const action = useWorkbenchAction(async () => {
    setPreview(false);
    setChanges({});
    await Promise.all([refresh(), sources.refetch()]);
  });
  const name = (id: string) => files.find((f) => f.id === id)?.filename ?? id;
  if (!scope && !fixed) return null;
  if (!scope && fixed)
    return (
      <details
        data-unsaved-draft={preview || action.isPending || draft.source_ids.length > 0 || undefined}
        className="space-y-2"
      >
        <summary className="text-body cursor-pointer font-medium">{ui("고정값 예약 전환")}</summary>
        <p className={hintClass}>
          {ui("현재 고정값 · {0} · {1} · {2}", [
            name(fixed.workbook_id),
            fixed.sheet + "!" + fixed.cell,
            String(fixed.value),
          ])}
        </p>
        {fixedSource && (
          <p className={hintClass}>
            {ui("자료")} · {name(fixedSource)}
          </p>
        )}
        {preview ? (
          <>
            <h4 ref={previewHeading} tabIndex={-1} className="text-body font-semibold">
              {ui("전환 내용 확인")}
            </h4>
            <p className="text-body">{ui("다음에 생성되는 회차부터 아래 공지 범위를 적용합니다.")}</p>
            <NoticeScopeSummary scope={draft} files={files} timezone={timezone} />
            <Button
              type="button"
              disabled={action.isPending}
              onClick={() =>
                action.mutate(() =>
                  apiClient.post(path + "/convert-notice", {
                    confirmed: true,
                    confirm_target_change: draft.targets.some(
                      (t) => t.sheet !== fixed.sheet || t.cell !== fixed.cell,
                    ),
                    notice_scope: draft,
                  }),
                )
              }
            >
              {ui("이 범위로 전환")}
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={action.isPending}
              onClick={() => setPreview(false)}
            >
              {ui("다시 편집")}
            </Button>
          </>
        ) : (
          <form
            className="space-y-2"
            onSubmit={(e) => {
              e.preventDefault();
              setPreview(true);
            }}
          >
            <NoticeUpload room={room} refresh={sources.refetch} />
            <NoticeScopeFields scope={draft} change={setDraft} files={files} lockBook />
            <Button type="submit" variant="outline">
              {ui("전환 내용 확인")}
            </Button>
          </form>
        )}
        <Notice error={sources.error ?? action.error} />
      </details>
    );
  if (!scope) return null;
  const ids = [
    ...new Set([...scope.source_ids, ...noticeFiles(files, scope.workbook_id).map((f) => f.id)]),
  ];
  const edits = Object.entries(changes).filter(([, value]) => value);
  const labels: Record<string, string> = {
    detach: "이 방에서 첨부 분리",
    add: "공지 등록",
    remove: "등록 해제",
    renew: "현재 원본으로 재등록",
  };
  const operationLabel = (id: string, operation: string) =>
    ui(
      operation === "remove" && !scope.source_ids.includes(id)
        ? "이 예약에서 제외"
        : labels[operation]!,
    );
  return (
    <details
      data-unsaved-draft={preview || action.isPending || edits.length > 0 || undefined}
      className="space-y-2"
    >
      <summary className="text-body cursor-pointer font-medium">{ui("공지 등록 관리")}</summary>
      <NoticeScopeSummary scope={scope} timezone={timezone} files={files} />
      {preview ? (
        <div className="space-y-2">
          <h4 ref={previewHeading} tabIndex={-1} className="text-body font-semibold">
            {ui("등록 변경 확인")}
          </h4>
          <ul>
            {edits.map(([id, edit]) => {
              const referencedBy =
                edit === "detach"
                  ? roomRules.filter(
                      ({ task }) =>
                        task?.source_id === id ||
                        task?.change?.workbook_id === id ||
                        task?.notice_scope?.workbook_id === id ||
                        task?.notice_scope?.source_ids.includes(id),
                    )
                  : [];
              return (
                <li key={id}>
                  {name(id)} · {operationLabel(id, edit)}
                  {referencedBy.length > 0 && (
                    <p>
                      {ui("이 첨부를 사용하는 예약 · {0}", [
                        referencedBy.map((r) => r.name).join(", "),
                      ])}
                    </p>
                  )}
                </li>
              );
            })}
          </ul>
          {edits.some(([, op]) => op === "remove" || op === "detach") && (
            <p>{ui("이 예약은 다시 등록할 때까지 같은 내용의 첨부를 비교 대상에서 제외합니다.")}</p>
          )}
          {edits.some(([, op]) => op === "detach") && (
            <p>
              {ui(
                "이 방의 다른 예약에서도 이 첨부를 읽을 수 없게 됩니다. 이전 문서와 원본 파일은 보존됩니다.",
              )}
            </p>
          )}
          <Button
            disabled={action.isPending}
            onClick={() =>
              action.mutate(() =>
                apiClient.patch(path + "/notices", {
                  confirmed: true,
                  register_ids: edits
                    .filter(([, op]) => op === "add" || op === "renew")
                    .map(([id]) => id),
                  detach_ids: edits.filter(([, op]) => op === "detach").map(([id]) => id),
                  remove_ids: edits.filter(([, op]) => op === "remove").map(([id]) => id),
                }),
              )
            }
          >
            {ui("공지 등록 변경 확정")}
          </Button>
          <Button variant="outline" disabled={action.isPending} onClick={() => setPreview(false)}>
            {ui("다시 편집")}
          </Button>
        </div>
      ) : (
        <>
          <NoticeUpload room={room} refresh={sources.refetch} />
          {ids.map((id) => (
            <label className={fieldClass} key={id}>
              {name(id)}
              <select
                className={selectClass}
                value={changes[id] ?? ""}
                onChange={(e) => setChanges({ ...changes, [id]: e.target.value })}
              >
                <option value="">
                  {scope.source_ids.includes(id) ? ui("등록 유지") : ui("미등록")}
                </option>
                {(scope.source_ids.includes(id)
                  ? ["remove", "renew", "detach"]
                  : ["add", "remove", "detach"]
                ).map((op) => (
                  <option key={op} value={op}>
                    {operationLabel(id, op)}
                  </option>
                ))}
              </select>
            </label>
          ))}
          <p className={hintClass}>{ui("새 공지는 원래 방에 첨부한 뒤 등록하세요.")}</p>
          <Button variant="outline" disabled={!edits.length} onClick={() => setPreview(true)}>
            {ui("등록 변경 확인")}
          </Button>
        </>
      )}
      <Notice error={action.error ?? sources.error} />
    </details>
  );
}
