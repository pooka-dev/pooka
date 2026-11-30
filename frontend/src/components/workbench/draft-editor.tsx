"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useId, useRef, useState } from "react";
import { AliasPanel, type WorkAlias } from "./alias-panel";
import { ColumnRules, useColumnRules } from "./column-rules";
import { ExternalPreview } from "./external-preview";
import { adaptOutboundPreview, type OutboundReviewAdapter } from "./outbound-review";
import { outboundReviewText } from "./outbound-review-copy";
import type { ReviewRecovery } from "./outbound-review-feedback";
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

const legacyReviewAdapter: OutboundReviewAdapter = {
  async prepare(path, scope) {
    const response = await apiClient.post(path + "/preview", { ...scope, allow_external: false });
    return adaptOutboundPreview(response);
  },
  execute(path, scope, approval) {
    if (approval.kind !== "consent") {
      return Promise.reject(new Error("Unsupported outbound review decision."));
    }
    return apiClient.post(path + "/execute", { ...scope, allow_external: true, preview_id: approval.previewId });
  },
};

export function DraftEditor({
  run,
  roomId,
  path,
  refresh,
  reviewAdapter = legacyReviewAdapter,
  openLatestEdit,
}: {
  run: DocumentRun;
  roomId: string;
  path: string;
  refresh: () => Promise<unknown>;
  reviewAdapter?: OutboundReviewAdapter;
  openLatestEdit?: () => void | Promise<unknown>;
}) {
  const ui = useWorkspaceText();
  const termsId = useId();
  const evidencePanel = useRef<HTMLDivElement>(null);
  const termsPanel = useRef<HTMLDetailsElement>(null);
  const termsInput = useRef<HTMLTextAreaElement>(null);
  const runtimeSelect = useRef<HTMLSelectElement>(null);
  const manualPanel = useRef<HTMLDivElement>(null);
  const [rechecking, setRechecking] = useState(false);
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
  const localAction = useWorkbenchAction(refresh);
  const externalAction = useWorkbenchAction(refresh);
  const refreshAfterExecutionError = () => {
    void refresh();
  };
  const executing = localAction.isPending || externalAction.isPending;
  const ordered = doctor.data?.priorities.document ?? [];
  const eligible =
    doctor.data?.runtimes.filter((r) => r.available && r.protected && r.id !== "ego-lite") ?? [];
  const preferred = ordered.find((id) => eligible.some((r) => r.id === id));
  const runtime = eligible.find((r) => r.id === (engine || preferred));
  const localRuntimes = eligible.filter((r) => r.location === "local");
  const preferredLocal = ordered.find((id) => localRuntimes.some((r) => r.id === id));
  const local = localRuntimes.find((r) => r.id === preferredLocal) ?? localRuntimes[0];
  const [protectionRevision, setProtectionRevision] = useState(0);
  const resetConsent = () => setProtectionRevision((n) => n + 1);
  const columns = useColumnRules(
    roomPath(roomId) + "/documents/runs/" + run.id + "/column-rules",
    resetConsent,
  );
  const consentKey = JSON.stringify([
    path,
    run.id,
    run.base_version_id,
    run.base_sha256,
    run.edit_revision_id,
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
    executing;

  function openManualChange() {
    const details = manualPanel.current?.querySelector<HTMLDetailsElement>(":scope > details");
    if (!details) return;
    details.open = true;
    details.querySelector<HTMLElement>("select, input")?.focus();
  }

  function recover(target: ReviewRecovery) {
    switch (target) {
      case "terms":
        if (termsPanel.current) termsPanel.current.open = true;
        termsInput.current?.focus();
        break;
      case "evidence": {
        const evidence = evidencePanel.current;
        const selected = evidence?.querySelector<HTMLInputElement>("input:checked");
        (selected ?? evidence?.querySelector<HTMLInputElement>("input"))?.focus();
        break;
      }
      case "local":
        if (local) {
          localAction.reset();
          setEngine(local.id);
          runtimeSelect.current?.focus();
        }
        break;
      case "manual":
        openManualChange();
        break;
      case "latest-edit":
        void (openLatestEdit ?? refresh)();
        break;
    }
  }

  if (run.targets.length === 0) return null;

  return (
    <div className="space-y-4">
      <div ref={evidencePanel}>
        <EvidenceSelection run={run} refs={refs} onChange={setRefs} disabled={executing} />
      </div>
      <div className="space-y-2">
        <label className={fieldClass}>{ui("변경안을 제안할 실행기")}
          <select
            ref={runtimeSelect}
            className={selectClass}
            value={engine}
            disabled={executing}
            onChange={(e) => {
              localAction.reset();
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
        <details ref={termsPanel}>
          <summary className={disclosureClass}>{ui("이번 작업에 추가할 마스킹 표현")}</summary>
          <label className={fieldClass} htmlFor={termsId}>{ui("한 줄에 한 개 (최대 64개)")}
            <Textarea
              ref={termsInput}
              id={termsId}
              aria-invalid={terms.length > 64}
              aria-describedby={terms.length > 64 ? termsId + "-error" : undefined}
              value={termsText}
              disabled={executing}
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
            runtimeLabel={runtime.label}
            excerpts={run.evidence.filter((excerpt) => refs.includes(excerpt.evidence_ref))}
            disabled={blocked}
            rechecking={rechecking}
            canChooseLocal={!!local}
            recover={recover}
            prepare={() => {
              setRechecking(true);
              return reviewAdapter.prepare(path, scope);
            }}
            execute={(approval) =>
              externalAction.mutateAsync(() => reviewAdapter.execute(path, scope, approval), {
                onError: refreshAfterExecutionError,
              })
            }
          />
        ) : (
          <>
            <Button
              size="sm"
              disabled={blocked}
              onClick={() =>
                localAction.mutate(
                  () => apiClient.post(path + "/execute", { ...scope, allow_external: false }),
                  { onError: refreshAfterExecutionError },
                )
              }
            >
              {localAction.isPending ? ui("처리 중…") : ui("실행기로 변경안 생성")}
            </Button>
            {localAction.isError && (
              <div className="space-y-2">
                <Notice error={localAction.error} />
                <p className={hintClass}>{outboundReviewText(ui.locale, "localFailure")}</p>
                <Button size="sm" variant="outline" onClick={openManualChange}>
                  {ui("변경 값 직접 입력")}
                </Button>
              </div>
            )}
          </>
        )}
      </div>
      <div ref={manualPanel}>
        <ManualChange run={run} refs={refs} path={path} complete={() => void refresh()} />
      </div>
    </div>
  );
}
