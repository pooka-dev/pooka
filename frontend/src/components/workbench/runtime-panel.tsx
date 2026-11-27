"use client";

import { useId, useState } from "react";
import Link from "next/link";
import { ArrowUp, ArrowDown } from "lucide-react";
import { LocalModelPanel } from "./local-model-panel";
import { AliasPanel } from "./alias-panel";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { apiClient } from "@/lib/api-client";
import { ROUTES } from "@/lib/constants";
import { useCliRunGuardStore } from "@/stores/cli-run-guard-store";
import { UsageGuidance } from "./usage-guidance";
import {
  Notice,
  WorkbenchStatus,
  fieldClass,
  hintClass,
  safeLink,
  sectionClass,
  selectClass,
  useWorkbenchAction,
  useWorkbenchData,
  type Doctor,
  type TaskType,
} from "./shared";

const taskNames = { document: "문서 검토", web: "웹 조사", chat: "채팅" };
const authNames = {
  unknown: "인증 미확인",
  not_required: "인증 불필요",
  not_configured: "인증 미설정",
  configured: "인증 설정됨",
};

function Routing({ doctor, refresh }: { doctor: Doctor; refresh: () => Promise<unknown> }) {
  const [task, setTask] = useState<TaskType>("document");
  const [order, setOrder] = useState<string[] | null>(null);
  const ids = order ?? doctor.priorities[task];
  const save = useWorkbenchAction(async () => {
    await refresh();
    setOrder(null);
  });
  const reorder = (index: number, other: number) => {
    const next = [...ids];
    const a = next[index],
      b = next[other];
    if (a === undefined || b === undefined) return;
    next[index] = b;
    next[other] = a;
    setOrder(next);
  };
  return (
    <section className={sectionClass}>
      <h3 className="text-heading font-semibold">실행 우선순위</h3>
      <label className={fieldClass}>
        작업 유형
        <select
          className={selectClass}
          value={task}
          disabled={save.isPending}
          onChange={(e) => {
            setTask(e.target.value as TaskType);
            setOrder(null);
          }}
        >
          {Object.entries(taskNames).map(([id, label]) => (
            <option key={id} value={id}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <ol className="divide-y">
        {ids.map((id, i) => {
          const label = doctor.runtimes.find((r) => r.id === id)?.label ?? id;
          return (
            <li key={id} className="text-body min-h-control flex flex-wrap items-center gap-1 py-1">
              <span className="mr-auto min-w-0 wrap-anywhere">
                {i + 1}. {label}
              </span>
              <Button
                variant="ghost"
                size="icon-sm"
                aria-label={label + " 우선순위 올리기"}
                disabled={!i || save.isPending}
                onClick={() => reorder(i, i - 1)}
              >
                <ArrowUp />
              </Button>
              <Button
                variant="ghost"
                size="icon-sm"
                aria-label={label + " 우선순위 내리기"}
                disabled={i === ids.length - 1 || save.isPending}
                onClick={() => reorder(i, i + 1)}
              >
                <ArrowDown />
              </Button>
            </li>
          );
        })}
      </ol>
      <Button
        size="sm"
        disabled={!order || save.isPending}
        onClick={() =>
          save.mutate(() => apiClient.put("/workbench/runtime/priorities", { task, order: ids }))
        }
      >
        순서 저장
      </Button>
      <Notice error={save.error} />
    </section>
  );
}

interface Storage {
  limit_bytes: number;
  used_bytes: number;
  files_bytes: number;
  database_bytes: number;
  free_bytes: number;
}
const mib = 1024 * 1024;
function StoragePanel() {
  const formId = useId();
  const storage = useWorkbenchData<Storage>("storage");
  const [limit, setLimit] = useState("");
  const save = useWorkbenchAction(async () => {
    await storage.refetch();
    setLimit("");
  });
  return (
    <section className={sectionClass}>
      <h3 className="text-heading font-semibold">로컬 저장 공간</h3>
      <Notice error={storage.error ?? save.error} />
      {storage.data && (
        <>
          <p className={hintClass}>
            파일 {(storage.data.files_bytes / mib).toFixed(1)} MiB · 데이터베이스{" "}
            {(storage.data.database_bytes / mib).toFixed(1)} MiB · 디스크 여유{" "}
            {(storage.data.free_bytes / mib).toFixed(0)} MiB
          </p>
          <form
            className="flex flex-wrap items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              save.mutate(() =>
                apiClient.put("/workbench/storage", { limit_bytes: Number(limit) * mib }),
              );
            }}
          >
            <label htmlFor={formId + "-0"} className={fieldClass}>
              사용 한도 (MiB)
              <Input
                id={formId + "-0"}
                required
                type="number"
                min="1"
                step="1"
                max={Math.floor(Number.MAX_SAFE_INTEGER / mib)}
                placeholder={String(Math.ceil(storage.data.limit_bytes / mib))}
                value={limit}
                onChange={(e) => setLimit(e.target.value)}
              />
            </label>
            <Button type="submit" size="sm" disabled={!limit || save.isPending}>
              한도 저장
            </Button>
          </form>
        </>
      )}
    </section>
  );
}

export function RuntimePanel({ roomId }: { roomId?: string }) {
  const query = useWorkbenchData<Doctor>("runtime/doctor");
  const runActive = useCliRunGuardStore((state) => state.busy);
  return (
    <div className="space-y-4">
      <section className={sectionClass}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-heading font-semibold">실행 환경 점검</h3>
          <Button
            size="sm"
            variant="outline"
            disabled={query.isFetching}
            onClick={() => query.refetch()}
          >
            다시 점검
          </Button>
        </div>
        <Notice error={query.error} />
        {query.isPending && (
          <p role="status" className={hintClass}>
            로컬 환경을 확인하고 있습니다…
          </p>
        )}
        {query.data?.runtimes.map((r) => (
          <div key={r.id} className="text-body min-w-0 space-y-2 border-t pt-2">
            <p className="font-medium wrap-anywhere">
              {r.label} {r.model && <span className="text-muted-foreground">{r.model}</span>}
            </p>
            <div className="flex flex-wrap items-center gap-1">
              <WorkbenchStatus>{r.installed ? "감지됨" : "미감지"}</WorkbenchStatus>
              <WorkbenchStatus>{authNames[r.auth]}</WorkbenchStatus>
              <WorkbenchStatus tone={r.protected && r.available ? "success" : "neutral"}>
                {r.protected && r.available ? "보호 실행 가능" : "보호 실행 불가"}
              </WorkbenchStatus>
            </div>
            <p className={hintClass}>{r.detail}</p>
            {!r.installed && safeLink(r.install_url) && (
              <a
                className="text-link underline underline-offset-2"
                href={safeLink(r.install_url)}
                target="_blank"
                rel="noreferrer"
              >
                공식 설치 안내
              </a>
            )}
          </div>
        ))}
      </section>
      {roomId ? (
        <>
          <AliasPanel roomId={roomId} />
          {runActive ? (
            <p role="status" className={hintClass}>실행이 끝나면 기기 실행 환경 설정을 열 수 있습니다.</p>
          ) : (
            <Button variant="outline" asChild>
              <Link href={ROUTES.SETTINGS_RUNTIME}>기기 실행 환경 설정 열기</Link>
            </Button>
          )}
        </>
      ) : (
        <>
          <section className={sectionClass}><UsageGuidance /></section>
          <LocalModelPanel refreshDoctor={query.refetch} />
          {query.data && <Routing doctor={query.data} refresh={query.refetch} />}
          <StoragePanel />
        </>
      )}
    </div>
  );
}
