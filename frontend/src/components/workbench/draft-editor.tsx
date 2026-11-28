"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useId, useState } from "react";
import { AliasPanel, type WorkAlias } from "./alias-panel";
import { ColumnRules, useColumnRules } from "./column-rules";
import { ExternalPreview } from "./external-preview";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { EvidenceSelection } from "./evidence-selection";
import { ManualChange } from "./manual-change";
import { apiClient } from "@/lib/api-client";
import {
  Notice,
  disclosureClass,
  roomPath,
  fieldClass,
  hintClass,
  selectClass,
  useWorkbenchAction,
  useWorkbenchData,
  type Doctor,
  type DocumentRun,
} from "./shared";

export function DraftEditor({
  run,
  roomId,
  path,
  refresh,
}: {
  run: DocumentRun;
  roomId: string;
  path: string;
  refresh: () => Promise<unknown>;
}) {
  const ui = useWorkspaceText();
  const termsId = useId();
  const [refs, setRefs] = useState<string[]>([]);
  const [engine, setEngine] = useState("");
  const [workAliases, setWorkAliases] = useState<WorkAlias[]>([]);
  const [termsText, setTermsText] = useState("");
  const terms = Array.from(
    new Set(
      termsText
        .split(/\r?\n/)
        .map((t) => t.trim())
        .filter(Boolean),
    ),
  );
  const doctor = useWorkbenchData<Doctor>("runtime/doctor");
  const action = useWorkbenchAction(refresh);
  const ordered = doctor.data?.priorities.document ?? [];
  const eligible =
    doctor.data?.runtimes.filter((r) => r.available && r.protected && r.id !== "ego-lite") ?? [];
  const preferred = ordered.find((id) => eligible.some((r) => r.id === id));
  const runtime = eligible.find((r) => r.id === (engine || preferred));
  const [protectionRevision, setProtectionRevision] = useState(0);
  const resetConsent = () => setProtectionRevision((n) => n + 1);
  const columns = useColumnRules(
    roomPath(roomId) + "/documents/runs/" + run.id + "/column-rules",
    resetConsent,
  );
  const consentKey = JSON.stringify([
    run.id,
    runtime?.id,
    runtime?.model,
    refs,
    terms,
    workAliases,
    protectionRevision,
    columns.rules,
  ]);
  const scope = {
    engine: runtime?.id ?? "",
    evidence_refs: refs,
    ...(workAliases.length ? { additional_aliases: workAliases } : {}),
    ...(terms.length ? { additional_terms: terms } : {}),
  };
  const blocked =
    columns.blocked ||
    !refs.length ||
    refs.length > 32 ||
    terms.length > 64 ||
    workAliases.length > 64 ||
    terms.some((t) => t.length > 256) ||
    !runtime ||
    action.isPending;
  const execute = (previewId?: string) =>
    action.mutate(
      () =>
        apiClient.post(path + "/execute", {
          ...scope,
          allow_external: !!previewId,
          ...(previewId ? { preview_id: previewId } : {}),
        }),
      {
        onError: () => {
          void refresh();
        },
      },
    );

  if (run.targets.length === 0) return null;

  return (
    <div className="space-y-4">
      <EvidenceSelection run={run} refs={refs} onChange={setRefs} disabled={action.isPending} />
      <div className="space-y-2">
        <label className={fieldClass}>{ui("변경안을 제안할 실행기")}
          <select
            className={selectClass}
            value={engine}
            disabled={action.isPending}
            onChange={(e) => {
              setEngine(e.target.value);
            }}
          >
            <option value="">
              {preferred ? ui("저장된 우선순위 사용") : ui("사용 가능한 실행기를 선택하세요")}
            </option>
            {eligible.map((r) => (
              <option key={r.id} value={r.id}>
                {r.label} · {r.location === "local" ? ui("로컬") : ui("외부")}
              </option>
            ))}
          </select>
        </label>
        {runtime && (
          <p className="text-body wrap-anywhere">
            {runtime.label}
            {runtime.model && " · " + runtime.model} ·{" "}
            {runtime.location === "local" ? ui("이 기기에서 추론") : ui("외부 제공자에서 추론")}
          </p>
        )}
        {!doctor.isPending && !eligible.length && (
          <p className={hintClass}>{ui("실행 환경에서 모델 연결 상태를 확인하거나 아래에 변경 값을 직접 입력하세요.")}
          </p>
        )}
        <Notice error={doctor.error} />
        <ColumnRules run={run} controls={columns} />
        <details>
          <summary className={disclosureClass}>{ui("이번 작업에 추가할 마스킹 표현")}</summary>
          <label className={fieldClass} htmlFor={termsId}>{ui("한 줄에 한 개 (최대 64개)")}
            <Textarea
              id={termsId}
              aria-invalid={terms.length > 64}
              aria-describedby={terms.length > 64 ? termsId + "-error" : undefined}
              value={termsText}
              maxLength={16384}
              onChange={(e) => setTermsText(e.target.value)}
            />
          </label>
          {terms.length > 64 && (
            <p id={termsId + "-error"} role="alert" className="text-body text-status-danger mt-1">{ui("64개 이하로 줄여주세요.")}
            </p>
          )}
        </details>
        <details>
          <summary className={disclosureClass}>{ui("이번 작업의 별칭 확인")}</summary>
          <p className={hintClass}>{ui("같은 대상인지 확인한 표기만 적용하세요. 결정을 보류하면 별도 표기로 처리합니다.")}
          </p>
          {!!workAliases.length && (
            <ul className="divide-y">
              {workAliases.map((entry) => (
                <li
                  key={entry.alias}
                  className="text-body flex flex-wrap items-center justify-between gap-2 py-1"
                >
                  <span className="min-w-0 wrap-anywhere">
                    {entry.alias} → {entry.canonical}{ui("· 이번 작업")}
                  </span>
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={() =>
                      setWorkAliases(workAliases.filter((a) => a.alias !== entry.alias))
                    }
                  >{ui("보류")}
                  </Button>
                </li>
              ))}
            </ul>
          )}
          <AliasPanel
            roomId={roomId}
            workbookValues={run.targets.flatMap((t) =>
              typeof t.expected_value === "string" && t.expected_value.trim()
                ? [t.expected_value]
                : [],
            )}
            onRoomChange={resetConsent}
            onUseOnce={(choice) =>
              setWorkAliases((current) => [
                ...current.filter((a) => a.alias !== choice.alias),
                choice,
              ])
            }
          />
        </details>
        {runtime?.location === "external" ? (
          <ExternalPreview
            key={consentKey}
            path={path}
            runtime={runtime}
            scope={scope}
            disabled={blocked}
            execute={execute}
          />
        ) : (
          <Button size="sm" disabled={blocked} onClick={() => execute()}>
            {action.isPending ? ui("처리 중…") : ui("실행기로 변경안 생성")}
          </Button>
        )}
      </div>
      <ManualChange run={run} refs={refs} path={path} complete={() => void refresh()} />
      <Notice error={action.error} />
    </div>
  );
}
