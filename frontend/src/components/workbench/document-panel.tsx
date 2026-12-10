"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import dynamic from "next/dynamic";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Download, FileSpreadsheet } from "lucide-react";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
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
import { VerifiedCellRow } from "./verified-cell-row";
import { CheckpointRestore } from "./checkpoint-restore";
import { ApprovedDocumentActions } from "./approved-document-actions";
import {
  Notice,
  WorkbenchStatus,
  checkboxClass,
  disclosureClass,
  hintClass,
  roomPath,
  sectionClass,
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

function DocumentApprovalReview({
  roomId,
  run,
  reviewDisabled,
  approvalDisabled,
  approve,
  refresh,
  focusAfterApproval,
  open,
  onReviewChange,
}: {
  run: DocumentRun;
  roomId: string;
  reviewDisabled: boolean;
  approvalDisabled: boolean;
  approve: (confirmUnverified: boolean, selectedTargets?: string[]) => Promise<void>;
  refresh: () => Promise<unknown>;
  focusAfterApproval: () => void;
  open: boolean;
  onReviewChange: (open: boolean) => void;
}) {
  const ui = useWorkspaceText();
  const action = useWorkbenchAction(refresh);
  const [excluded, setExcluded] = useState<Set<string>>(() => new Set());
  const [ready, setReady] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [confirmUnverified, setConfirmUnverified] = useState(false);
  const opener = useRef<HTMLButtonElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const pendingFocus = useRef<"open" | "close" | null>(null);
  const onReviewReady = useCallback(() => setReady(true), []);
  const staleNotice = action.error instanceof ApiError && action.error.code === "STALE_NOTICE";
  const selected = run.changes.filter((change) => !excluded.has(change.target_ref));
  const partial = selected.length !== run.changes.length;
  const canSelect = !run.notice_run_id && !run.edit_revision_id && run.changes.length > 1;
  const needsVerification = run.status === "REVIEW_REQUIRED" &&
    (!partial || selected.some((change) => change.grounding === "unsupported"));
  function toggle(targetRef: string) {
    setConfirmUnverified(false);
    setExcluded((previous) => {
      const next = new Set(previous);
      if (next.has(targetRef)) next.delete(targetRef);
      else next.add(targetRef);
      return next;
    });
  }
  useEffect(() => {
    if (!open) {
      setConfirmUnverified(false);
      setReady(false);
    }
  }, [open]);

  async function refreshReview() {
    setRefreshing(true);
    try {
      await refresh();
    } finally {
      setRefreshing(false);
    }
  }

  useLayoutEffect(() => {
    const target = pendingFocus.current;
    if (!target) return;
    pendingFocus.current = null;
    (target === "open" ? heading.current : opener.current)?.focus({ preventScroll: true });
  }, [open]);

  function changeOpen(next: boolean) {
    if (action.isPending) return;
    if (next) setReady(false);
    setConfirmUnverified(false);
    action.reset();
    pendingFocus.current = next ? "open" : "close";
    onReviewChange(next);
  }

  return (
    <>
      <Button ref={opener} type="button" size="decision" hidden={open} disabled={reviewDisabled} aria-expanded={open}
        onClick={() => changeOpen(!open)}>{ui("변경안 검토")}</Button>
      {open && <section aria-label={ui("변경 선택")} className="border-workspace-divider min-w-0 space-y-3 rounded-md border p-3">
        <header className="space-y-1">
          <h3 ref={heading} tabIndex={-1} className="text-body font-semibold">{ui("변경 선택")}</h3>
          <p className={hintClass}>{ui("검토한 변경을 {0}의 현재 확정본으로 저장합니다.", [run.workbook_filename])}</p>
        </header>
        <div className="min-w-0 space-y-3">
          {!ready && <p role="status">{ui("기록을 불러오고 있습니다…")}</p>}
          {canSelect && <p className={hintClass} role="status">{ui("{0}개 중 {1}개 반영", [run.changes.length, selected.length])}</p>}
          <ReviewSurface run={run} onReady={onReviewReady} selection={canSelect ? {
            excluded, toggle, disabled: action.isPending,
          } : undefined} />
          {needsVerification && (
            <label className="text-body flex items-start gap-2">
              <input
                type="checkbox"
                className={checkboxClass}
                checked={confirmUnverified}
                disabled={action.isPending || !ready}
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
          <div className="flex flex-wrap justify-end gap-2">
            <Button type="button" variant="outline" disabled={action.isPending} onClick={() => changeOpen(false)}>
              {ui("Cancel")}
            </Button>
            <Button
              type="button"
              size="decision"
              className="max-sm:min-h-11"
              disabled={
                !selected.length || !ready || staleNotice || reviewDisabled || approvalDisabled || action.isPending || refreshing ||
                (needsVerification && !confirmUnverified)
              }
              onClick={() =>
                action.mutate(async () => {
                  await approve(confirmUnverified, partial ? selected.map((change) => change.target_ref) : undefined);
                  focusAfterApproval();
                })
              }
            >
              {ui(action.isPending ? "확정 중…" : "확인")}
            </Button>
          </div>
        </div>
      </section>}
    </>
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
  headingRef,
  approvalOpen,
  onReviewChange,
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
  headingRef?: React.RefObject<HTMLHeadingElement | null>;
  approvalOpen: boolean;
  onReviewChange: (open: boolean) => void;
}) {
  const ui = useWorkspaceText();
  const action = useWorkbenchAction(refresh);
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
        <h3 ref={headingRef} tabIndex={-1} className="text-body min-w-0 font-semibold wrap-anywhere">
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
        <ol aria-label={ui("문서 체크포인트")} className="text-meta text-muted-foreground flex flex-wrap gap-x-4 gap-y-1">
          <li>{ui("작업 전")} · <span className="font-mono">{run.base_version_id.slice(0, 8)}</span></li>
          {readyToApprove && <li>{ui("변경안")} · {ui("{0}개 변경", [run.changes.length])}</li>}
          {run.status === "APPROVED" && <li aria-current={run.is_current ? "step" : undefined}>
            {ui(run.is_current ? "현재 확정본" : "이전 확정본")} · <span className="font-mono">{run.draft_file_id?.slice(0, 8)}</span>
          </li>}
        </ol>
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
      {!!run.excluded_changes?.length && (
        <details className="text-body space-y-2">
          <summary className={disclosureClass}>{ui("반영하지 않은 제안 {0}개", [run.excluded_changes.length])}</summary>
          {run.proposal_file_id && <Button asChild size="sm" variant="outline">
            <a href={draftDownload(roomId, run.id)} download>{ui("저장된 편집 사본 받기")}</a>
          </Button>}
          {run.excluded_changes.map((change) => (
            <VerifiedCellRow key={change.target_ref} run={{ ...run, changes: [change] }} targetRef={change.target_ref} />
          ))}
        </details>
      )}
      {run.status === "READY" && blockStaleEdit && <p role="status">{ui("셀 수정이 끝나면 새 AI 요청을 준비하세요.")}</p>}
      {run.status === "READY" && !blockStaleEdit && (
        <DraftEditor run={run} roomId={roomId} path={path} refresh={refresh} />
      )}
      {readyToApprove && (
        <div className="space-y-3">
          <div hidden={approvalOpen} className="space-y-2">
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
          </div>
          <DocumentApprovalReview roomId={roomId}
            run={run}
            reviewDisabled={savingCorrection || headChanging || action.isPending}
            approvalDisabled={blockStaleEdit}
            refresh={refresh}
            focusAfterApproval={focusAfterApproval}
            open={approvalOpen}
            onReviewChange={onReviewChange}
            approve={(confirmUnverified, selectedTargets) =>
              changeHead(() =>
                apiClient.post(path + "/approve", {
                  base_version_id: run.base_version_id,
                  confirm_unverified: confirmUnverified,
                  ...(selectedTargets && { selected_targets: selectedTargets }),
                }),
              )
            }
          />
        </div>
      )}
      {restore && current?.draft_file_id && (
        <CheckpointRestore path={path} version={run} current={current}
          disabled={blockStaleEdit || headChanging || action.isPending}
          restore={(base, edit) => changeHead(async () => {
            const result = await apiClient.post<DocumentRun>(path + "/restore", { base_version_id: base, expected_edit_revision_id: edit });
            selectNewRun(result);
          })}
          refresh={refresh}
        />
      )}
      <div className="flex flex-wrap gap-2">
        {run.status === "APPROVED" && run.draft_file_id ? (
          <ApprovedDocumentActions room={roomId} version={run} />
        ) : run.draft_file_id && !readyToApprove ? (
          <DownloadFile id={run.draft_file_id}>{ui("초안 다운로드")}</DownloadFile>
        ) : null}
        {!approvalOpen && (readyToApprove || ["READY", "EXECUTING", "FAILED"].includes(run.status)) && (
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

const documentSteps = ["기준 문서", "근거", "보호 사본", "변경안", "확정"];

export function DocumentPanel({
  roomId,
  files,
  snapshot,
  selectedRunId,
  onEditorDirty,
}: {
  roomId: string;
  files: ChatMessageFile[];
  snapshot?: { id: string; filename: string };
  selectedRunId?: string;
  onEditorDirty: (dirty: boolean) => void;
}) {
  const ui = useWorkspaceText();
  const path = roomPath(roomId) + "/documents/runs";
  const [page, setPage] = useState(0);
  const [step, setStep] = useState(selectedRunId ? 3 : 0);
  const [furthestStep, setFurthestStep] = useState(selectedRunId ? 3 : 0);
  const [preparing, setPreparing] = useState(!selectedRunId);
  const [approvalOpen, setApprovalOpen] = useState(false);
  const [stepFocus, setStepFocus] = useState(0);
  const stepHeading = useRef<HTMLHeadingElement>(null);
  const [workbook, setWorkbook] = useState<string>();
  const [editorDirty, setEditorDirty] = useState(false);
  const [editorEpoch, setEditorEpoch] = useState(0);
  const [changingHead, setChangingHead] = useState<string>();
  const [hancom, setHancom] = useState<{ id: string; filename: string }>();
  const [editorRequest, setEditorRequest] = useState<EditorRequest>();
  const opener = useRef<HTMLElement | null>(null);
  useLayoutEffect(() => {
    if (!stepFocus) return;
    stepHeading.current?.focus({ preventScroll: true });
  }, [stepFocus]);
  function goTo(next: number) {
    setStep(next);
    setFurthestStep((current) => Math.max(current, next));
    if (next < 4) setApprovalOpen(false);
    setStepFocus((count) => count + 1);
  }
  const updateEditing = useCallback((dirty: boolean) => {
    setEditorDirty(dirty);
    onEditorDirty(dirty);
    if (dirty) setEditorRequest(undefined);
  }, [onEditorDirty]);

  function openBook(id: string) {
    if (id === changingHead) return;
    opener.current = document.activeElement as HTMLElement | null;
    setWorkbook(id);
  }
  function closeBook() {
    setWorkbook(undefined);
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
  const detailHeading = useRef<HTMLHeadingElement>(null);
  const focusWhenLoaded = useRef(selectedRunId);
  const renderedRunId = run?.id;
  useEffect(() => {
    if (renderedRunId && focusWhenLoaded.current === renderedRunId) {
      if (run?.status === "APPROVED") {
        setStep(4);
        setFurthestStep(4);
      }
      detailHeading.current?.focus();
      focusWhenLoaded.current = undefined;
    }
  }, [renderedRunId, run?.status]);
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
    setPreparing(false);
    goTo(r.status === "APPROVED" ? 4 : 3);
    void query.refetch();
  };
  function selectVersion(runId: string, status: DocumentRun["status"]) {
    setPreparing(false);
    setApprovalOpen(false);
    setId(runId);
    goTo(status === "APPROVED" ? 4 : 3);
  }
  const showingRun = run && (step === 3 && !preparing || step === 4 && (run.status === "APPROVED" || approvalOpen));
  return (
    <div
      className="space-y-4"
      data-unsaved-draft={editorDirty || approvalOpen || Boolean(editorRequest) || undefined}
    >
      <nav aria-label={ui("문서 작업 단계")} className="bg-background sticky top-0 z-10 pt-1">
        <ol className="border-workspace-divider flex flex-wrap items-center gap-1 border-b pb-2">
          {documentSteps.map((label, index) => (
            <li key={label}>
              <Button type="button" size="compact" variant={index === step ? "secondary" : "ghost"}
                aria-current={index === step ? "step" : undefined}
                disabled={index !== step && index > furthestStep && (index !== 4 || !current.length)}
                onClick={() => goTo(index)}>{ui(label)}</Button>
            </li>
          ))}
        </ol>
      </nav>
      <h3 ref={stepHeading} tabIndex={-1} className="text-heading">{ui(documentSteps[step] ?? "기준 문서")}</h3>
      {current.length > 0 && (step === 0 || step === 4) && (
        <section className={sectionClass}>
          <h3 className="text-body font-semibold">{ui("현재 확정본")}</h3>
          {current.map((r) => (
            <div key={r.id} className="flex flex-wrap items-center gap-2">
              <FileSpreadsheet className="size-4" aria-hidden />
              <span className="text-body mr-auto min-w-0 wrap-anywhere">{r.workbook_filename}</span>
              <Button type="button" size="sm" variant="ghost" disabled={!!workbook || changingHead === r.workbook_id} onClick={() => openBook(r.workbook_id)}>{ui("장부 편집")}</Button>
              <Button size="sm" variant="outline" onClick={() => selectVersion(r.id, r.status)}>{ui("확정본 보기")}</Button>
            </div>
          ))}
        </section>
      )}
      <div className={workbook && hancom ? "grid gap-4 xl:grid-cols-2" : "space-y-4"}>
        {workbook && <WorkbookEditor key={workbook + ":" + editorEpoch} room={roomId} workbook={workbook} reload={editorEpoch} headChanging={changingHead === workbook} onSaved={selectNewRun}
          onClose={closeBook}
          onDiscard={() => { void refresh(); }}
          onDirtyChange={updateEditing}
          onAsk={(request) => { setEditorRequest(request); setPreparing(true); goTo(1); }} />}
        {hancom && <HancomPreview key={hancom.id} room={roomId} document={hancom.id} filename={hancom.filename} onClose={() => setHancom(undefined)} />}
      </div>
      <div hidden={step === 4 || step === 3 && !preparing}>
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
        step={step}
        onStep={(next) => { setPreparing(true); goTo(next); }}
      />
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-body font-semibold">{ui("작업 · 버전 기록")}</h3>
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
      {!!runOptions.length && (
        <DropdownMenu modal={false}>
          <DropdownMenuTrigger asChild>
            <Button type="button" variant="outline" size="sm" aria-label={ui("작업 선택")}>{ui("작업 선택")}</Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" className="max-h-72 max-w-[min(80vw,25rem)] overflow-auto">
            {runOptions.map((r) => <DropdownMenuItem key={r.id} data-document-run={r.id} onSelect={() => selectVersion(r.id, r.status)}>
              {r.workbook_filename} · {r.targets[0]?.cell} · {ui(labels[r.status])} · {new Date(r.created_at).toLocaleString(ui.locale)}
            </DropdownMenuItem>)}
          </DropdownMenuContent>
        </DropdownMenu>
      )}
      {showingRun && (
        // Keep focus target on the card heading so clicking controls inside the section never scrolls on WebKit.
        <section id="selected-document-version" data-document-run={run.id} className="grid gap-3">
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
            focusAfterApproval={() => { setApprovalOpen(false); goTo(4); }}
            headingRef={detailHeading}
            approvalOpen={approvalOpen}
            onReviewChange={(open) => { setApprovalOpen(open); setStep(open ? 4 : 3); }}
            onHeadChanged={(approved) => {
              if (approved === workbook && !editorDirty) {
                setEditorRequest(undefined);
                setEditorEpoch((epoch) => epoch + 1);
              }
            }}
          />
          {!approvalOpen && <Button type="button" variant="ghost" size="sm" className="justify-self-start"
            onClick={() => { setPreparing(true); goTo(0); }}>{ui("새 변경안 준비")}</Button>}
        </section>
      )}
    </div>
  );
}
