"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useState } from "react";
import { ArrowUp, ArrowDown } from "lucide-react";
import { isApiRunner } from "@/api/api-keys";
import { ApiKeyConnect } from "./api-key-connect";
import { CliConnect, isCliAccount } from "./cli-connect";
import { DefaultModelSelect } from "./default-model-select";
import { RunnerAccounts, useAccountSummary } from "./runner-accounts";
import { RunnerUsagePanel } from "./runner-usage";
import { TokenUsageSummary } from "./token-usage";
import { DesktopSetupGuide } from "./desktop-setup-guide";
import { StoragePanel } from "./storage-panel";
import { DefaultWorkspaceSection } from "./default-workspace-section";
import { LocalModelPanel } from "./local-model-panel";
import { AliasPanel } from "./alias-panel";
import { Button } from "@/components/ui/button";
import { apiClient } from "@/lib/api-client";
import { useSettingsViewStore } from "@/stores/settings-view-store";
import { UsageGuidance } from "./usage-guidance";
import { UsageStatisticsSettings } from "@/components/settings/usage-statistics";
import {
  Notice,
  WorkbenchStatus,
  fieldClass,
  hintClass,
  safeLink,
  sectionClass,
  selectClass,
  useWorkbenchAction,
  type Doctor,
  type RuntimeInfo,
  type TaskType,
} from "./shared";
import { useRuntimeDoctor } from "@/domain/runtime/use-runtime-doctor";

const taskNames = { document: "문서 검토", web: "웹 조사", chat: "채팅" };
const authNames = {
  unknown: "인증 미확인",
  not_required: "인증 불필요",
  not_configured: "인증 미설정",
  configured: "인증 설정됨",
};

function saveRuntimeDiagnostics(doctor: Doctor) {
  const runtimes = doctor.runtimes.map(({ id, version, installed, auth, available, protected: protection }) => ({
    id, version, installed, auth, available, protected: protection,
  }));
  const bytes = JSON.stringify({ desktop: doctor.desktop, runtimes }, null, 2) + "\n";
  const url = URL.createObjectURL(new Blob([bytes], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "pooka-diagnostics.json";
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function DesktopInformation({ doctor }: { doctor: Doctor }) {
  const ui = useWorkspaceText();
  const desktop = doctor.desktop;
  if (!desktop) return null;
  return (
    <section className={sectionClass}>
      <h3 className="text-body font-semibold">{ui("앱 정보")}</h3>
      <dl className="text-body grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
        <dt>POOKA</dt><dd>{desktop.app_version}</dd>
        <dt>VeilKit</dt><dd>{desktop.veilkit_version}</dd>
        <dt>{ui("운영체제")}</dt><dd>{desktop.platform} {desktop.os_version} ({desktop.architecture})</dd>
        {desktop.storage_revision && <><dt>{ui("저장 버전")}</dt><dd>{desktop.storage_revision}</dd></>}
      </dl>
      <Button size="sm" variant="outline" onClick={() => saveRuntimeDiagnostics(doctor)}>
        {ui("진단 JSON 저장")}
      </Button>
    </section>
  );
}

function Routing({ doctor, refresh }: { doctor: Doctor; refresh: () => Promise<unknown> }) {
  const ui = useWorkspaceText();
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
      <h3 className="text-body font-semibold">{ui("실행 우선순위")}</h3>
      <label className={fieldClass}>{ui("작업 유형")}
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
              {ui(label)}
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
                aria-label={label + (" " + ui("우선순위 올리기") + "")}
                disabled={!i || save.isPending}
                onClick={() => reorder(i, i - 1)}
              >
                <ArrowUp />
              </Button>
              <Button
                variant="ghost"
                size="icon-sm"
                aria-label={label + (" " + ui("우선순위 내리기") + "")}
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
      >{ui("순서 저장")}
      </Button>
      <Notice error={save.error} />
    </section>
  );
}

// Browsers have their own settings section.
const BROWSER_RUNTIMES = new Set(["ego-lite", "chrome"]);

const isAccountEngine = (id: string): id is "claude" | "codex" => id === "claude" || id === "codex";

export function RuntimeAccountRow({ runtime }: { runtime: RuntimeInfo }) {
  const ui = useWorkspaceText();
  const summary = useAccountSummary();
  if (!isCliAccount(runtime.id) || runtime.auth !== "configured") return null;
  const account = runtime.account;
  const name = account?.source === "added" && account.label ? account.label : ui("시스템 기본값");
  return (
    <div className="rounded-md border px-3 py-2" data-testid={`runtime-account-${runtime.id}`}>
      <div className="flex flex-wrap items-center gap-1">
        <span className="font-medium">{name}</span>
        <WorkbenchStatus tone="success">{ui("활성")}</WorkbenchStatus>
      </div>
      <p className={hintClass}>{summary(account, ui("이 기기의 기본 로그인을 사용합니다."))}</p>
    </div>
  );
}

function RunnerStatusList({ roomId }: { roomId?: string }) {
  const ui = useWorkspaceText();
  const query = useRuntimeDoctor({ fresh: true });
  return (
      <section className={sectionClass}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-body font-semibold">{ui("실행 환경 점검")}</h3>
          <Button
            size="sm"
            variant="outline"
            disabled={query.isFetching}
            onClick={() => query.refetch()}
          >{ui("다시 점검")}
          </Button>
        </div>
        <Notice error={query.error} />
        {query.isPending && (
          <p role="status" className={hintClass}>{ui("로컬 환경을 확인하고 있습니다…")}
          </p>
        )}
        {query.data?.runtimes.filter((r) => !roomId ? !BROWSER_RUNTIMES.has(r.id) : true).map((r) => (
          <div key={r.id} className="text-body min-w-0 space-y-2 border-t pt-2">
            <p className="font-medium wrap-anywhere">
              {r.label}{r.version ? ` · ${r.version}` : ""} {r.model && <span className="text-muted-foreground">{r.model}</span>}
            </p>
            <div className="flex flex-wrap items-center gap-1">
              <WorkbenchStatus>{r.installed ? ui("감지됨") : ui("미감지")}</WorkbenchStatus>
              <WorkbenchStatus>{ui(authNames[r.auth] ?? authNames.unknown)}</WorkbenchStatus>
              <WorkbenchStatus tone={r.protected && r.available ? "success" : "neutral"}>
                {r.protected && r.available ? ui("보호 실행 가능") : ui("보호 실행 불가")}
              </WorkbenchStatus>
            </div>
            {!roomId && isAccountEngine(r.id) && r.installed && r.protocol !== "unsupported"
              ? <RunnerAccounts runtime={{ ...r, id: r.id }} />
              : <RuntimeAccountRow runtime={r} />}
            {isCliAccount(r.id) ? (
              <CliConnect runtime={{ ...r, id: r.id }} allowDisconnect={!roomId} />
            ) : isApiRunner(r.id) ? (
              <ApiKeyConnect runtime={{ ...r, id: r.id }} />
            ) : <p className={hintClass}>{r.detail && ui(r.detail)}</p>}
            {!roomId && (isCliAccount(r.id) || isApiRunner(r.id)) && <DefaultModelSelect runtime={r} />}
            {!roomId && (r.id === "claude" || r.id === "codex" || r.id === "agy") && r.available && (
              <RunnerUsagePanel engine={r.id} label={r.label}
                account={r.account?.source === "added" ? r.account.id : null} />
            )}
            {isApiRunner(r.id) && <TokenUsageSummary engine={r.id} room={roomId} />}
            {!isCliAccount(r.id) && !isApiRunner(r.id) && !r.installed && safeLink(r.install_url) && (
              <a
                className="text-link underline underline-offset-2"
                href={safeLink(r.install_url)}
                target="_blank"
                rel="noreferrer"
              >{ui("공식 설치 안내")}
              </a>
            )}
          </div>
        ))}
      </section>
  );
}

/** Settings → Runners: connection, accounts and default models of each runner, and routing. */
export function RunnerSettings() {
  const query = useRuntimeDoctor();
  return (
    <div className="space-y-4">
      <DesktopSetupGuide />
      <RunnerStatusList />
      <section className={sectionClass}><UsageGuidance /></section>
      <LocalModelPanel refreshDoctor={query.refetch} />
      {query.data && <Routing doctor={query.data} refresh={query.refetch} />}
    </div>
  );
}

/** Settings → App and storage: app information, usage guidance and statistics, storage. */
export function AppSettings() {
  const query = useRuntimeDoctor();
  return (
    <div className="space-y-4">
      {query.data && <DesktopInformation doctor={query.data} />}
      <UsageStatisticsSettings />
      <DefaultWorkspaceSection />
      <StoragePanel />
    </div>
  );
}

/** The room's runtime tab: runner status and room aliases. Device settings open over the chat. */
export function RuntimePanel({ roomId }: { roomId?: string }) {
  const ui = useWorkspaceText();
  const openSettings = useSettingsViewStore((state) => state.open);
  if (!roomId) return <RunnerSettings />;
  return (
    <div className="space-y-4">
      <RunnerStatusList roomId={roomId} />
      <AliasPanel roomId={roomId} />
      <Button variant="outline" onClick={(event) => openSettings("runners", event.currentTarget)}>
        {ui("기기 실행 환경 설정 열기")}
      </Button>
    </div>
  );
}
