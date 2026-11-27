"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import dynamic from "next/dynamic";
import { useEffect, useRef, useState } from "react";
import { Download, FileSpreadsheet } from "lucide-react";
import { Button } from "@/components/ui/button";
import { apiClient } from "@/lib/api-client";
import { getFileUrl } from "@/lib/file-api";
import type { ChatMessageFile } from "@/types";
import { ManualChange } from "./manual-change";
import { DraftEditor } from "./draft-editor";
import { DocumentInputs } from "./document-inputs";
import { FilePseudonymPanel } from "./file-pseudonym-panel";
import { ApprovedDocumentActions } from "./approved-document-actions";
import {
  Notice,
  WorkbenchStatus,
  checkboxClass,
  disclosureClass,
  fieldClass,
  hintClass,
  roomPath,
  sectionClass,
  selectClass,
  useWorkbenchAction,
  useWorkbenchData,
  type DocumentRun,
} from "./shared";

const ReviewSurface = dynamic(() => import("./review-surface").then((m) => m.ReviewSurface), {
  ssr: false,
});

const labels = {
  READY: "근거 선택",
  EXECUTING: "실행 중",
  FAILED: "실행 실패",
  REVIEW_REQUIRED: "근거 확인 필요",
  DRAFT_READY: "승인 대기",
  APPROVED: "확정",
  REJECTED: "반려",
};

const documentTones = {
  READY: "neutral",
  EXECUTING: "neutral",
  FAILED: "danger",
  REVIEW_REQUIRED: "warning",
  DRAFT_READY: "warning",
  APPROVED: "success",
  REJECTED: "neutral",
} as const;

function DownloadFile({ id, children }: { id: string; children: React.ReactNode }) {
  return (
    <Button asChild size="sm" variant="outline">
      <a href={getFileUrl(id) + "?disposition=attachment"} download>
        <Download aria-hidden />
        {children}
      </a>
    </Button>
  );
}

function RunCard({
  run,
  path,
  current,
  selectNewRun,
  roomId,
  refresh,
}: {
  run: DocumentRun;
  path: string;
  current?: DocumentRun;
  selectNewRun: (r: DocumentRun) => void;
  roomId: string;
  refresh: () => Promise<unknown>;
}) {
  const ui = useWorkspaceText();
  const action = useWorkbenchAction(refresh);
  const [confirm, setConfirm] = useState(false);
  const readyToApprove = run.status === "REVIEW_REQUIRED" || run.status === "DRAFT_READY";
  const restore = run.status === "APPROVED" && !run.is_current && !!current?.draft_file_id;
  return (
    <section className={sectionClass}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h3 className="text-heading min-w-0 font-semibold wrap-anywhere">
          {run.workbook_filename}
        </h3>
        <WorkbenchStatus live tone={documentTones[run.status]}>
          {ui(labels[run.status])}
        </WorkbenchStatus>
      </div>
      <div className="text-body space-y-1">
        <p className="wrap-anywhere">{ui("근거 파일 ·")}{" "}
          <a
            className="text-link underline underline-offset-2"
            href={getFileUrl(run.source_id) + "?disposition=attachment"}
            download
          >
            {run.source_filename}
          </a>
        </p>
        <p className={hintClass}>{ui("기준 버전 ·")} {run.base_version_id}</p>
        {run.status === "APPROVED" && <p className={hintClass}>{ui("확정 버전 ·")} {run.id.slice(0, 8)}</p>}
      </div>
      {run.diagnostics.length > 0 && (
        <details className="text-body">
          <summary className={disclosureClass}>{ui("검증 내역")}</summary>
          <ul className="mt-2 space-y-1 wrap-anywhere">
            {run.diagnostics.map((d) => (
              <li key={d}>{d}</li>
            ))}
          </ul>
        </details>
      )}
      {/* Without A2UI frames the surface falls back to the trusted rows and keeps run notices. */}
      <ReviewSurface run={run} />
      {run.status === "READY" && (
        <DraftEditor run={run} roomId={roomId} path={path} refresh={refresh} />
      )}
      {readyToApprove && (
        <div className="space-y-3">
          <ManualChange run={run} path={path} complete={selectNewRun} />
          {run.status === "REVIEW_REQUIRED" && (
            <label className="text-body flex items-start gap-2">
              <input
                type="checkbox"
                className={checkboxClass}
                checked={confirm}
                onChange={(e) => setConfirm(e.target.checked)}
              />{ui("자동 검증되지 않은 변경 값을 원문에서 확인했습니다.")}
            </label>
          )}
          <Button
            size="decision"
            disabled={action.isPending || (run.status === "REVIEW_REQUIRED" && !confirm)}
            onClick={() =>
              action.mutate(() =>
                apiClient.post(path + "/approve", {
                  base_version_id: run.base_version_id,
                  confirm_unverified: confirm,
                }),
              )
            }
          >{ui("검토한 초안 확정")}
          </Button>
        </div>
      )}
      {restore && (
        <div className="space-y-2">
          <label className="text-body flex items-start gap-2">
            <input
              type="checkbox"
              className={checkboxClass}
              checked={confirm}
              onChange={(e) => setConfirm(e.target.checked)}
            />{ui("이 버전을 새 확정본으로 복원합니다.")}
          </label>
          <Button
            variant="outline"
            size="decision"
            disabled={!confirm || action.isPending}
            onClick={() =>
              action.mutate(() =>
                apiClient.post(path + "/restore", { base_version_id: current?.draft_file_id }),
              )
            }
          >{ui("이 버전 복원")}
          </Button>
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        {run.status === "APPROVED" && run.draft_file_id ? (
          <ApprovedDocumentActions room={roomId} version={run} />
        ) : run.draft_file_id ? (
          <DownloadFile id={run.draft_file_id}>{ui("초안 다운로드")}</DownloadFile>
        ) : null}
        {(readyToApprove || ["READY", "EXECUTING", "FAILED"].includes(run.status)) && (
          <Button
            size="sm"
            variant="ghost"
            disabled={action.isPending}
            onClick={() => action.mutate(() => apiClient.post(path + "/reject"))}
          >{ui("작업 반려")}
          </Button>
        )}
      </div>
      <Notice error={action.error} />
      {action.error && (
        <Button variant="outline" size="sm" onClick={refresh}>{ui("최신 상태 확인")}
        </Button>
      )}
    </section>
  );
}

export function DocumentPanel({
  roomId,
  files,
  snapshot,
  selectedRunId,
}: {
  roomId: string;
  files: ChatMessageFile[];
  snapshot?: { id: string; filename: string };
  selectedRunId?: string;
}) {
  const ui = useWorkspaceText();
  const path = roomPath(roomId) + "/documents/runs";
  const [page, setPage] = useState(0);
  const pageSize = 20;
  const heads = useWorkbenchData<DocumentRun[]>(path + "?current_only=true&limit=100");
  const query = useWorkbenchData<DocumentRun[]>(
    path + `?limit=${pageSize}&skip=${page * pageSize}`,
    (data) => (data?.some((r) => r.status === "EXECUTING") ? 3000 : false),
  );
  const runs = query.data ?? [];
  const [id, setId] = useState("");
  const requestedId = id || selectedRunId;
  const requested = runs.find((r) => r.id === requestedId);
  const selected = useWorkbenchData<DocumentRun>(
    path + "/" + (requestedId ?? ""),
    (data) => (data?.status === "EXECUTING" ? 3000 : false),
    !!requestedId && !requested,
  );
  const run = requested ?? selected.data ?? (requestedId ? undefined : runs[0]);
  const detail = useRef<HTMLElement>(null);
  const focusWhenLoaded = useRef(selectedRunId);
  const renderedRunId = run?.id;
  useEffect(() => {
    if (renderedRunId && focusWhenLoaded.current === renderedRunId) {
      detail.current?.focus();
      focusWhenLoaded.current = undefined;
    }
  }, [renderedRunId]);
  const runOptions = run && !runs.some((entry) => entry.id === run.id) ? [run, ...runs] : runs;
  const current = (heads.data ?? []).filter((r) => r.is_current && r.draft_file_id);
  const refresh = () =>
    Promise.all([
      query.refetch(),
      heads.refetch(),
      ...(requestedId && !requested ? [selected.refetch()] : []),
    ]);
  const selectNewRun = (r: DocumentRun) => {
    setPage(0);
    setId(r.id);
    void query.refetch();
  };
  return (
    <div className="space-y-4">
      {current.length > 0 && (
        <section className={sectionClass}>
          <h3 className="text-heading font-semibold">{ui("현재 확정본")}</h3>
          {current.map((r) => (
            <div key={r.id} className="flex flex-wrap items-center gap-2">
              <FileSpreadsheet className="size-4" aria-hidden />
              <span className="text-body mr-auto min-w-0 wrap-anywhere">{r.workbook_filename}</span>
              <Button size="sm" variant="outline" onClick={() => {
                if (r.id === renderedRunId) detail.current?.focus();
                else {
                  focusWhenLoaded.current = r.id;
                  setId(r.id);
                }
              }}>{ui("확정본 보기")}</Button>
            </div>
          ))}
        </section>
      )}
      <FilePseudonymPanel key={roomId} roomId={roomId} />
      <DocumentInputs
        roomId={roomId}
        path={path}
        files={files}
        runs={runs}
        snapshot={snapshot}
        created={selectNewRun}
      />
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-heading font-semibold">{ui("작업 · 버전 기록")}</h3>
        <Button variant="ghost" size="sm" disabled={query.isFetching} onClick={refresh}>{ui("새로고침")}
        </Button>
      </div>
      <Notice error={selected.error ?? query.error ?? heads.error} />
      {(page > 0 || runs.length === pageSize) && (
        <nav className="text-body flex flex-wrap items-center gap-2" aria-label={ui("문서 기록 페이지")}>
          <Button size="sm" variant="outline" disabled={!page} onClick={() => setPage(page - 1)}>{ui("최근 기록")}
          </Button>
          <span>{page + 1}</span>
          <Button
            size="sm"
            variant="outline"
            disabled={runs.length < pageSize}
            onClick={() => setPage(page + 1)}
          >{ui("이전 기록")}
          </Button>
        </nav>
      )}
      {(query.isPending || (!!requestedId && !requested && selected.isPending)) && (
        <p role="status" className={hintClass}>{ui("기록을 불러오고 있습니다…")}
        </p>
      )}
      {query.data?.length === 0 && (
        <p className={hintClass}>{ui("이 방에 저장된 문서 작업이 없습니다.")}</p>
      )}
      {run && (
        <section ref={detail} id="selected-document-version" tabIndex={-1} className="grid gap-3">
          <label className={fieldClass}>{ui("작업 선택")}
            <select className={selectClass} value={run.id} onChange={(e) => setId(e.target.value)}>
              {runOptions.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.workbook_filename} · {r.targets[0]?.cell} · {ui(labels[r.status])} ·{" "}
                  {new Date(r.created_at).toLocaleString(ui.locale)}
                </option>
              ))}
            </select>
          </label>
          <RunCard
            key={run.id + run.status}
            run={run}
            roomId={roomId}
            selectNewRun={selectNewRun}
            path={"/workbench/" + path + "/" + run.id}
            current={current.find((r) => r.workbook_id === run.workbook_id)}
            refresh={refresh}
          />
        </section>
      )}
    </div>
  );
}
