"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useState } from "react";
import { AppearanceRange } from "@/components/settings/appearance-range";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ApiError, apiClient } from "@/lib/api-client";
import {
  Notice, fieldClass, hintClass, sectionClass, useWorkbenchAction, useWorkbenchData,
} from "./shared";

interface Storage {
  limit_bytes: number;
  used_bytes: number;
  files_bytes: number;
  database_bytes: number;
  free_bytes: number;
  remaining_bytes: number;
  memory_limit_bytes: number;
  memory_used_bytes: number;
  memory_evicted_feeds: number;
  memory_trimmed_events: number;
  sqlite_cache_kib: number;
  warning_percent: number;
}

const mib = 1024 * 1024;
const fields = [
  ["limit_bytes", "저장 한도 (MiB)", 1, Math.floor(Number.MAX_SAFE_INTEGER / mib), mib],
  ["memory_limit_bytes", "임시 출력 메모리 한도 (MiB)", 1, 64, mib],
  ["sqlite_cache_kib", "SQLite 연결당 캐시 목표 (KiB)", 256, 65536, 1],
] as const;

export function StoragePanel() {
  const ui = useWorkspaceText();
  const formatMiB = (bytes: number) => (bytes / mib).toLocaleString(ui.locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 }) + " MiB";
  const storage = useWorkbenchData<Storage>("storage");
  const [numbers, setNumbers] = useState<Record<string, string>>({});
  const [warning, setWarning] = useState<number | null>(null);
  const save = useWorkbenchAction(async () => {
    setNumbers({});
    setWarning(null);
    await storage.refetch();
  });
  const state = storage.data;
  const usedPercent = state ? Math.floor(100 * state.used_bytes / state.limit_bytes) : 0;
  const memoryPercent = state ? Math.floor(100 * state.memory_used_bytes / state.memory_limit_bytes) : 0;
  const diskLow = state && state.free_bytes <= state.limit_bytes - state.used_bytes &&
    state.free_bytes <= state.limit_bytes * (100 - state.warning_percent) / 100;
  const unreadable = storage.error instanceof ApiError &&
    (storage.error.code === "STORAGE_SETTINGS_UNREADABLE" ||
      (storage.error.status === 503 && storage.error.message.includes(".storage-limit.json")));
  return (
    <section className={sectionClass}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-heading font-semibold">{ui("로컬 저장 공간과 메모리")}</h3>
        <Button size="sm" variant="outline" disabled={storage.isFetching || save.isPending}
          onClick={() => storage.refetch()}>{ui("사용량 새로고침")}
        </Button>
      </div>
      <Notice error={storage.error ?? save.error} />
      {unreadable && (
        <Button size="sm" variant="outline" disabled={save.isPending || storage.isFetching}
          onClick={() => save.mutate(() => apiClient.post("/workbench/storage/repair"))}>{ui("읽을 수 없는 저장 설정 복구")}
        </Button>
      )}
      {state && (
        <>
          <div className="grid gap-1">
            <p className="text-body">{ui("로컬 저장 공간")} {formatMiB(state.used_bytes)} / {formatMiB(state.limit_bytes)} · {usedPercent}%
            </p>
            <progress className="w-full accent-primary" aria-label={ui("로컬 저장 공간 사용량")}
              value={Math.min(state.used_bytes, state.limit_bytes)} max={state.limit_bytes} />
            <p className={hintClass}>{ui("파일 {0} · SQLite {1} · 디스크 여유 {2}", [formatMiB(state.files_bytes), formatMiB(state.database_bytes), formatMiB(state.free_bytes)])}
            </p>
            {(diskLow || usedPercent >= state.warning_percent || state.remaining_bytes === 0) && (
              <p role="status" className="text-body font-medium">
                {diskLow
                  ? ui("기기 디스크 공간이 부족합니다. 필요 없는 파일을 삭제해 공간을 확보하세요.")
                  : state.remaining_bytes === 0
                    ? ui("로컬 저장 공간이 부족합니다. 한도를 늘리거나 필요 없는 항목을 삭제하세요.")
                    : ui("로컬 저장 한도에 가까워졌습니다. 한도를 늘리거나 필요 없는 항목을 삭제하세요.")}
              </p>
            )}
          </div>
          <div className="grid gap-1">
            <p className="text-body">{ui("임시 실행 출력 메모리")} {formatMiB(state.memory_used_bytes)} / {formatMiB(state.memory_limit_bytes)} · {memoryPercent}%
            </p>
            <progress className="w-full accent-primary" aria-label={ui("임시 실행 출력 메모리 사용량")}
              value={state.memory_used_bytes} max={state.memory_limit_bytes} />
            <p className={hintClass}>{ui("정리 기준에 도달하면 오래된 종료 회차의 임시 출력부터 비웁니다. 채팅과 저장한 결과는 보관합니다.")}
            </p>
            {(memoryPercent >= state.warning_percent || state.memory_trimmed_events > 0) && (
              <p role="status" className="text-body font-medium">
                {memoryPercent >= state.warning_percent
                  ? ui("임시 출력 메모리에 여유가 부족합니다. 한도를 늘릴 수 있습니다.")
                  : ui("앱을 실행한 뒤 일부 오래된 임시 출력이 정리되었습니다.")}
              </p>
            )}
          </div>
          <form className="grid min-w-0 gap-3" onSubmit={(e) => {
            e.preventDefault();
            const values = Object.fromEntries(fields.flatMap(([key, , , , multiplier]) =>
              numbers[key] ? [[key, Number(numbers[key]) * multiplier]] : [],
            ));
            save.mutate(() => apiClient.put("/workbench/storage", {
              ...values,
              ...(warning === null ? {} : { warning_percent: warning }),
            }));
          }}>
            <div className="grid min-w-0 gap-2 sm:grid-cols-2">
              {fields.map(([key, label, min, max, multiplier]) => (
                <label key={key} className={fieldClass}>
                  {ui(label)}
                  <Input type="number" min={min} max={max} step="1" disabled={save.isPending}
                    value={numbers[key] ?? ""}
                    placeholder={String(Math.ceil(state[key] / multiplier))}
                    onChange={(e) => setNumbers({ ...numbers, [key]: e.target.value })} />
                </label>
              ))}
            </div>
            <AppearanceRange label={ui("저장 경고 및 임시 출력 정리 기준")}
              value={warning ?? state.warning_percent} unit="%" min={50} max={95} step={1}
              disabled={save.isPending} onChange={setWarning} />
            <Button className="justify-self-start" type="submit" size="sm"
              disabled={save.isPending || (warning === null && !Object.values(numbers).some(Boolean))}>{ui("한도 저장")}
            </Button>
          </form>
        </>
      )}
    </section>
  );
}
