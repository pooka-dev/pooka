"use client";

import type { NoticeScope, RoomSource } from "@/lib/schedule/contract";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { uploadFile } from "@/lib/file-api";
import {
  Notice,
  useWorkbenchAction,
  checkboxClass,
  fieldClass,
  hintClass,
  selectClass,
} from "./shared";

export function NoticeUpload({ room, refresh }: { room: string; refresh: () => Promise<unknown> }) {
  const ui = useWorkspaceText();
  const upload = useWorkbenchAction(refresh);
  return (
    <div>
      <label className={fieldClass}>
        {ui("이 방에 예약 자료 첨부")}
        <Input
          type="file"
          accept=".txt,.xlsx"
          disabled={upload.isPending}
          onChange={(event) => {
            const file = event.target.files?.[0];
            event.target.value = "";
            if (file) upload.mutate(() => uploadFile(file, room));
          }}
        />
      </label>
      <Notice error={upload.error} />
    </div>
  );
}

export function emptyNoticeScope(): NoticeScope {
  return {
    origin: "",
    vendor: "",
    workbook_id: "",
    source_ids: [],
    targets: [{ item: "", sheet: "", cell: "" }],
  };
}

export function noticeFiles(files: RoomSource[], book: string) {
  return files.filter((file) => file.id !== book && /\.(txt|xlsx)$/i.test(file.filename));
}

export function NoticeScopeSummary({
  scope,
  files,
  timezone,
}: {
  scope: NoticeScope;
  files: RoomSource[];
  timezone: string;
}) {
  const ui = useWorkspaceText();
  const fileName = (id: string) => files.find((file) => file.id === id)?.filename ?? id;
  return (
    <div className="text-body space-y-1 wrap-anywhere">
      <p>
        {scope.origin} · {scope.vendor}
      </p>
      <p>{ui("업무 기준일은 예정 회차의 현지 날짜입니다. ({0})", [timezone])}</p>
      <p>{fileName(scope.workbook_id)}</p>
      <ul>
        {scope.targets.map((t) => (
          <li key={t.sheet + "!" + t.cell}>
            {t.item} → {t.sheet}!{t.cell}
          </li>
        ))}
      </ul>
      <p>
        {scope.source_ids.length
          ? ui("등록 공지 · {0}", [scope.source_ids.map(fileName).join(", ")])
          : ui("등록 공지가 없으면 회차에서 자료를 요청합니다.")}
      </p>
    </div>
  );
}

export function NoticeScopeFields({
  scope,
  change,
  files,
  lockBook = false,
}: {
  scope: NoticeScope;
  change: (s: NoticeScope) => void;
  files: RoomSource[];
  lockBook?: boolean;
}) {
  const ui = useWorkspaceText();
  return (
    <fieldset className="min-w-0 space-y-3 rounded-md border p-3">
      <legend>{ui("공지 적용 범위")}</legend>
      <label className={fieldClass}>
        {ui("공지 출처")}
        <Input
          required
          maxLength={120}
          value={scope.origin}
          onChange={(e) => change({ ...scope, origin: e.target.value })}
        />
      </label>
      <label className={fieldClass}>
        {ui("거래처")}
        <Input
          required
          maxLength={120}
          value={scope.vendor}
          onChange={(e) => change({ ...scope, vendor: e.target.value })}
        />
      </label>
      <label className={fieldClass}>
        {ui("대상 XLSX")}
        <select
          required
          className={selectClass}
          disabled={lockBook}
          value={scope.workbook_id}
          onChange={(e) =>
            change({
              ...scope,
              workbook_id: e.target.value,
              source_ids: scope.source_ids.filter((id) => id !== e.target.value),
            })
          }
        >
          <option value="">{ui("XLSX 선택")}</option>
          {files
            .filter((f) => f.format === "workbook")
            .map((f) => (
              <option key={f.id} value={f.id}>
                {f.filename}
              </option>
            ))}
          {lockBook && !files.some((f) => f.id === scope.workbook_id) && (
            <option value={scope.workbook_id}>{scope.workbook_id}</option>
          )}
        </select>
      </label>
      {scope.targets.map((target, i) => (
        <fieldset key={i} className="grid gap-2 sm:grid-cols-3">
          <legend>{ui("대상 셀 {0}", [i + 1])}</legend>
          {(["item", "sheet", "cell"] as const).map((key) => (
            <label key={key} className={fieldClass}>
              {ui({ item: "공지 항목", sheet: "시트", cell: "셀" }[key])}
              <Input
                required
                maxLength={{ item: 120, sheet: 31, cell: 10 }[key]}
                pattern={key === "cell" ? "[A-Z]{1,3}[1-9][0-9]{0,6}" : undefined}
                value={target[key]}
                onChange={(e) =>
                  change({
                    ...scope,
                    targets: scope.targets.map((t, n) =>
                      n === i
                        ? {
                            ...t,
                            [key]: key === "cell" ? e.target.value.toUpperCase() : e.target.value,
                          }
                        : t,
                    ),
                  })
                }
              />
            </label>
          ))}
          {scope.targets.length > 1 && (
            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={() => change({ ...scope, targets: scope.targets.filter((_, n) => n !== i) })}
            >
              {ui("대상 셀 제거")}
            </Button>
          )}
        </fieldset>
      ))}
      <Button
        type="button"
        size="sm"
        variant="outline"
        disabled={scope.targets.length >= 32}
        onClick={() =>
          change({
            ...scope,
            targets: [
              ...scope.targets,
              { item: "", sheet: scope.targets.at(-1)?.sheet ?? "", cell: "" },
            ],
          })
        }
      >
        {ui("대상 셀 추가")}
      </Button>
      <fieldset className="space-y-1">
        <legend>{ui("등록할 공지")}</legend>
        {noticeFiles(files, scope.workbook_id).map((f) => (
          <label key={f.id} className="text-body flex items-start gap-2 wrap-anywhere">
            <input
              type="checkbox"
              className={checkboxClass}
              checked={scope.source_ids.includes(f.id)}
              disabled={!scope.source_ids.includes(f.id) && scope.source_ids.length >= 64}
              onChange={(e) =>
                change({
                  ...scope,
                  source_ids: e.target.checked
                    ? [...scope.source_ids, f.id]
                    : scope.source_ids.filter((id) => id !== f.id),
                })
              }
            />
            {f.filename}
          </label>
        ))}
        <p className={hintClass}>
          {ui("발행처를 확인한 이 방의 TXT·XLSX 공지를 최대 64개 선택하세요.")}
        </p>
      </fieldset>
    </fieldset>
  );
}
