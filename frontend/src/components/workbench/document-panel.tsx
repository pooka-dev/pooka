"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import dynamic from "next/dynamic";
import { useCallback, useEffect, useRef, useState } from "react";
import { Download, FileSpreadsheet } from "lucide-react";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { ReturnToNotice } from "./notice-run";
import { ApiError, apiClient } from "@/lib/api-client";
import { getFileUrl } from "@/lib/file-api";
import type { ChatMessageFile } from "@/types";
import { ManualChange } from "./manual-change";
import { DraftEditor } from "./draft-editor";
import { DocumentInputs } from "./document-inputs";
import { WorkbookEditor, type EditorRequest } from "./workbook-editor";
import { HancomPreview } from "./hancom-preview";
import { draftDownload } from "@/api/document-editor";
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

function DocumentApprovalDialog({
  roomId,
  run,
  reviewDisabled,
  approvalDisabled,
  approve,
  refresh,
  focusAfterApproval,
}: {
  run: DocumentRun;
  roomId: string;
  reviewDisabled: boolean;
  approvalDisabled: boolean;
  approve: (confirmUnverified: boolean) => Promise<void>;
  refresh: () => Promise<unknown>;
  focusAfterApproval: () => void;
}) {
  const ui = useWorkspaceText();
  const action = useWorkbenchAction(refresh);
  const [open, setOpen] = useState(false);
  const [ready, setReady] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [confirmUnverified, setConfirmUnverified] = useState(false);
  const approved = useRef(false);
  const onReviewReady = useCallback(() => setReady(true), []);
  const staleNotice = action.error instanceof ApiError && action.error.code === "STALE_NOTICE";
  const needsVerification = run.status === "REVIEW_REQUIRED";

  async function refreshReview() {
    setRefreshing(true);
    try {
      await refresh();
    } finally {
      setRefreshing(false);
    }
  }

  return (
    <AlertDialog
      open={open}
      onOpenChange={(next) => {
        if (action.isPending) return;
        approved.current = false;
        setConfirmUnverified(false);
        action.reset();
        setOpen(next);
      }}
    >
      <AlertDialogTrigger asChild>
        <Button type="button" size="decision" disabled={reviewDisabled}>{ui("변경안 검토")}</Button>
      </AlertDialogTrigger>
      <AlertDialogContent
        className="w-[calc(100%_-_2rem)] max-w-xl max-h-[calc(100dvh_-_2rem)] grid-rows-[auto_minmax(0,1fr)_auto] overflow-hidden"
        onEscapeKeyDown={(event) => {
          if (action.isPending) event.preventDefault();
        }}
        onCloseAutoFocus={(event) => {
          if (!approved.current) return;
          event.preventDefault();
          focusAfterApproval();
        }}
      >
        <AlertDialogHeader className="min-w-0 text-left">
          <AlertDialogTitle>{ui("변경 선택")}</AlertDialogTitle>
          <AlertDialogDescription className="wrap-anywhere">
            {ui("검토한 변경을 {0}의 현재 확정본으로 저장합니다.", [run.workbook_filename])}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <div className="min-h-0 min-w-0 space-y-3 overflow-y-auto overscroll-contain px-1">
          {!ready && <p role="status">{ui("기록을 불러오고 있습니다…")}</p>}
          <ReviewSurface run={run} onReady={onReviewReady} />
          {needsVerification && (
            <label className="text-body flex items-start gap-2">
              <input
                type="checkbox"
                className={checkboxClass}
                checked={confirmUnverified}
                disabled={action.isPending}
                onChange={(event) => setConfirmUnverified(event.target.checked)}
              />
              {ui("자동 검증되지 않은 변경 값을 원문에서 확인했습니다.")}
            </label>
          )}
        </div>
        <div className="min-w-0 space-y-2">
          <Notice error={action.error} />
          {staleNotice && run.notice_run_id && <ReturnToNotice room={roomId} runId={run.notice_run_id}/>}
          {action.error && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={refreshing}
              onClick={() => void refreshReview()}
            >
              {ui("최신 상태 확인")}
            </Button>
          )}
          <AlertDialogFooter className="flex-row justify-end gap-2 sm:space-x-0">
            <AlertDialogCancel disabled={action.isPending} className="mt-0 max-sm:min-h-11">
              {ui("Cancel")}
            </AlertDialogCancel>
            <Button
              type="button"
              size="decision"
              className="max-sm:min-h-11"
              disabled={
                !ready || staleNotice || reviewDisabled || approvalDisabled || action.isPending || refreshing ||
                (needsVerification && !confirmUnverified)
              }
              onClick={() =>
                action.mutate(async () => {
                  await approve(confirmUnverified);
                  approved.current = true;
                  setOpen(false);
                })
              }
            >
              {ui(action.isPending ? "확정 중…" : "확인")}
            </Button>
          </AlertDialogFooter>
        </div>
      </AlertDialogContent>
    </AlertDialog>
  );
}

function RunCard({
  run,
  path,
  current,
  selectNewRun,
  roomId,
  refresh,
  editorDirty,
  headChanging,
  setHeadChanging,
  onHeadChanged,
  focusAfterApproval,
}: {
  run: DocumentRun;
  path: string;
  current?: DocumentRun;
  selectNewRun: (r: DocumentRun) => void;
  roomId: string;
  refresh: () => Promise<unknown>;
  editorDirty: boolean;
  headChanging: boolean;
  setHeadChanging: (changing: boolean) => void;
  onHeadChanged: (workbook: string) => void;
  focusAfterApproval: () => void;
}) {
  const ui = useWorkspaceText();
  const action = useWorkbenchAction(refresh);
  const [confirm, setConfirm] = useState(false);
  const [savingCorrection, setSavingCorrection] = useState(false);
  const blockStaleEdit = editorDirty;
  const readyToApprove = run.status === "REVIEW_REQUIRED" || run.status === "DRAFT_READY";
  const restore = run.status === "APPROVED" && !run.is_current && !!current?.draft_file_id;
  async function changeHead(apply: () => Promise<unknown>) {
    setHeadChanging(true);
    try {
      await apply();
      onHeadChanged(run.workbook_id);
    } finally {
      setHeadChanging(false);
    }
  }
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
        {run.evidence.length > 0 && <p className="wrap-anywhere">{ui("근거 파일 ·")}{" "}
          <a
            className="text-link underline underline-offset-2"
            href={getFileUrl(run.source_id) + "?disposition=attachment"}
            download
          >
            {run.source_filename}
          </a>
        </p>}
        <p className={hintClass}>{ui("기준 버전 ·")} {run.base_version_id}</p>
        {run.status === "APPROVED" && <p className={hintClass}>{ui("확정 버전 ·")} {run.id.slice(0, 8)}</p>}
      </div>
      {run.notice_run_id && <ReturnToNotice room={roomId} runId={run.notice_run_id}/>}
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
      {!readyToApprove && <ReviewSurface run={run} />}
      {run.status === "READY" && blockStaleEdit && <p role="status">{ui("셀 수정이 끝나면 새 AI 요청을 준비하세요.")}</p>}
      {run.status === "READY" && !blockStaleEdit && (
        <DraftEditor run={run} roomId={roomId} path={path} refresh={refresh} />
      )}
      {readyToApprove && (
        <div className="space-y-3">
          {!run.notice_run_id && run.changes.every((change) => change.evidence_refs.length > 0) &&
            <ManualChange
              run={run}
              path={path}
              complete={selectNewRun}
              disabled={savingCorrection || headChanging}
              onSaving={setSavingCorrection}
            />}
          {run.draft_file_id && <Button asChild variant="outline">
            <a href={draftDownload(roomId, run.id)} download>{ui("저장된 편집 사본 받기")}</a>
          </Button>}
          <DocumentApprovalDialog roomId={roomId}
            run={run}
            reviewDisabled={savingCorrection || headChanging || action.isPending}
            approvalDisabled={blockStaleEdit}
            refresh={refresh}
            focusAfterApproval={focusAfterApproval}
            approve={(confirmUnverified) =>
              changeHead(() =>
                apiClient.post(path + "/approve", {
                  base_version_id: run.base_version_id,
                  confirm_unverified: confirmUnverified,
                }),
              )
            }
          />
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
            disabled={blockStaleEdit || headChanging || !confirm || action.isPending}
            onClick={() =>
              action.mutate(() =>
                changeHead(() =>
                  apiClient.post(path + "/restore", { base_version_id: current?.draft_file_id }),
                ),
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
  onEditorDirty,
  onEditorOpen,
}: {
  roomId: string;
  files: ChatMessageFile[];
  snapshot?: { id: string; filename: string };
  selectedRunId?: string;
  onEditorDirty: (dirty: boolean) => void;
  onEditorOpen: (open: boolean) => void;
}) {
  const ui = useWorkspaceText();
  const path = roomPath(roomId) + "/documents/runs";
  const [page, setPage] = useState(0);
  const [workbook, setWorkbook] = useState<string>();
  const [editorDirty, setEditorDirty] = useState(false);
  const [editorEpoch, setEditorEpoch] = useState(0);
  const [changingHead, setChangingHead] = useState<string>();
  const [hancom, setHancom] = useState<{ id: string; filename: string }>();
  const [editorRequest, setEditorRequest] = useState<EditorRequest>();
  const opener = useRef<HTMLElement | null>(null);
  const aiForm = useRef<HTMLDivElement>(null);
  const updateEditing = useCallback((dirty: boolean) => {
    setEditorDirty(dirty);
    onEditorDirty(dirty);
    if (dirty) setEditorRequest(undefined);
  }, [onEditorDirty]);

  function openBook(id: string) {
    if (id === changingHead) return;
    opener.current = document.activeElement as HTMLElement | null;
    setWorkbook(id);
    onEditorOpen(true);
  }
  function closeBook() {
    setWorkbook(undefined);
    onEditorOpen(false);
    setEditorDirty(false);
    onEditorDirty(false);
    opener.current?.focus();
  }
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
              <Button type="button" size="sm" variant="outline" disabled={!!workbook || changingHead === r.workbook_id} onClick={() => openBook(r.workbook_id)}>{ui("장부 편집")}</Button>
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
      {files.some((file) => /\.(xlsx|hwp|hwpx)$/i.test(file.filename)) && (
        <section className={sectionClass}>
          <h3 className="text-heading font-semibold">{ui("방에 올린 문서")}</h3>
          <div className="flex flex-wrap gap-2">
            {files.filter((file) => /\.(xlsx|hwp|hwpx)$/i.test(file.filename)).map((file) => (
              <Button key={file.id} type="button" variant="outline" disabled={/\.xlsx$/i.test(file.filename) && (!!workbook || changingHead === file.id)}
                onClick={() => {
                  if (/\.xlsx$/i.test(file.filename)) openBook(file.id);
                  else setHancom(file);
                }}>{file.filename}</Button>
            ))}
          </div>
        </section>
      )}
      <div className={workbook && hancom ? "grid gap-4 xl:grid-cols-2" : "space-y-4"}>
        {workbook && <WorkbookEditor key={workbook + ":" + editorEpoch} room={roomId} workbook={workbook} reload={editorEpoch} headChanging={changingHead === workbook} onSaved={selectNewRun}
          onClose={closeBook}
          onDiscard={() => { void refresh(); }}
          onDirtyChange={updateEditing}
          onAsk={(request) => { setEditorRequest(request); requestAnimationFrame(() => aiForm.current?.focus()); }} />}
        {hancom && <HancomPreview key={hancom.id} room={roomId} document={hancom.id} filename={hancom.filename} onClose={() => setHancom(undefined)} />}
      </div>
      <FilePseudonymPanel key={roomId} roomId={roomId} />
      <div ref={aiForm} tabIndex={-1}>
      <DocumentInputs key={editorRequest?.edit_id + ":" + editorRequest?.cell}
        editorRequest={editorRequest}
        openBook={workbook ? undefined : openBook}
        openHancom={(file) => setHancom(file)}
        roomId={roomId}
        path={path}
        files={files}
        runs={runs}
        snapshot={snapshot}
        created={selectNewRun}
      />
      </div>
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
            editorDirty={editorDirty && run.workbook_id === workbook}
            headChanging={Boolean(changingHead)}
            setHeadChanging={(changing) => setChangingHead(changing ? run.workbook_id : undefined)}
            focusAfterApproval={() => detail.current?.focus()}
            onHeadChanged={(approved) => {
              if (approved === workbook && !editorDirty) {
                setEditorRequest(undefined);
                setEditorEpoch((epoch) => epoch + 1);
              }
            }}
          />
        </section>
      )}
    </div>
  );
}
