"use client";

import { useEffect, useRef, useState } from "react";
import dynamic from "next/dynamic";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { draftDownload } from "@/api/document-editor";
import { useDiscardEditor, useEditor, useSaveEditor } from "@/domain/documents/editor";
import { getFileUrl } from "@/lib/file-api";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { Notice, sectionClass, type DocumentRun } from "./shared";
import { WorkbookCellForm } from "./workbook-cell-form";
import type { EditorSelection, GridHandle } from "./workbook-grid";

const Grid = dynamic(() => import("./workbook-grid"), { ssr: false });

export type EditorRequest = EditorSelection & { edit_id: string; book: { id: string; filename: string } };

export function WorkbookEditor({ room, workbook, reload, headChanging, onSaved, onAsk, onClose, onDirtyChange, onDiscard, onDraftChange }: {
  room: string;
  workbook: string;
  reload: number;
  headChanging: boolean;
  onSaved?: (run: DocumentRun) => void;
  onAsk?: (request: EditorRequest) => void;
  onClose?: () => void;
  onDirtyChange: (dirty: boolean) => void;
  onDiscard?: () => void;
  onDraftChange?: (id: string | null) => void;
}) {
  const ui = useWorkspaceText();
  const query = useEditor(room, workbook, reload);
  const save = useSaveEditor(room, workbook);
  const discard = useDiscardEditor(room, workbook);
  const grid = useRef<GridHandle | undefined>(undefined);
  const [ready, setReady] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [changeNumber, recordChange] = useState(0);
  const [editing, setEditing] = useState(false);
  const [unapplied, setUnapplied] = useState(false);
  const saving = useRef(false);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const [closing, setClosing] = useState(false);
  const [saved, setSaved] = useState<string | null>();
  const [error, setError] = useState<unknown>();
  const data = query.data;
  const draft = saved === undefined ? data?.edit_id : saved;
  const busy = save.isPending || discard.isPending || headChanging;
  const commitLatest = useRef<() => void>(() => {});
  async function commit(ask = false) {
    if (!grid.current || !data || saving.current) return;
    saving.current = true;
    clearTimeout(timer.current);
    setError(undefined);
    try {
      const target = ask ? grid.current.selection() : undefined;
      if (ask && !target) throw new Error(ui("AI에 요청할 셀 하나를 선택하세요."));
      let revision = draft;
      if (dirty || !draft) {
        const changes = grid.current.changes();
        if (!changes.length) {
          if (revision) {
            await discard.mutateAsync({ version: data.version, revision });
            onDiscard?.();
          }
          revision = null;
        } else {
          const run = await save.mutateAsync({
            changes, base_version_id: data.version, expected_edit_id: draft ?? null,
          });
          revision = run.id;
          onSaved?.(run);
        }
        setSaved(revision);
        setDirty(false);
      }
      if (target && revision) onAsk?.({ ...target, edit_id: revision, book: { id: workbook, filename: data.filename } });
    } catch (failure) {
      setError(failure);
    } finally {
      saving.current = false;
    }
  }
  commitLatest.current = () => void commit();
  useEffect(() => {
    onDirtyChange(editing || unapplied || dirty);
  }, [editing, unapplied, dirty, onDirtyChange]);
  useEffect(() => {
    if (data) onDraftChange?.(draft ?? null);
  }, [data, draft, onDraftChange]);
  useEffect(() => {
    if (!dirty || editing || unapplied) return;
    timer.current = setTimeout(() => commitLatest.current(), 1200);
    return () => clearTimeout(timer.current);
  }, [changeNumber, dirty, editing, unapplied]);
  return (
    <section
      data-unsaved-draft={dirty || editing || unapplied || undefined}
      className={sectionClass}
    >
      {onAsk && <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-body font-semibold">{data?.filename ?? ui("장부 편집")}</h3>
        <Button type="button" variant="ghost" disabled={busy} onClick={() => {
          if (dirty || editing || unapplied) setClosing(true);
          else onClose?.();
        }}>{ui("닫기")}</Button>
      </div>}
      <ConfirmDialog
        open={closing}
        onOpenChange={setClosing}
        title={ui("저장하지 않은 입력이 있습니다.")}
        description={ui("지금 화면을 벗어나면 저장 전 셀 변경이 사라집니다.")}
        cancelLabel={ui("계속 수정")}
        confirmLabel={ui("저장하지 않고 닫기")}
        destructive
        onConfirm={() => { setClosing(false); onClose?.(); }}
      />
      <Notice error={error ?? query.error} />
      {query.isPending && <p role="status">{ui("장부를 불러오는 중…")}</p>}
      {data && <div inert={busy}>
        <Grid workbook={data} onReady={(value) => { grid.current = value; setReady(!!value); }}
          onDirty={() => { setDirty(true); recordChange((count) => count + 1); }} onError={setError}
          onEditing={setEditing} />
      </div>}
      {data && ready && grid.current && (
        <WorkbookCellForm workbook={data} grid={grid.current} disabled={busy} onError={setError} onUnappliedChange={setUnapplied} />
      )}
      <div className="flex flex-wrap items-center gap-2">
        {onAsk && <Button asChild variant="outline">
          <a href={getFileUrl(workbook) + "?disposition=attachment"} download>{ui("업로드 원본 받기")}</a>
        </Button>}
        <Button disabled={!ready || busy || editing || unapplied || !dirty} onClick={() => void commit()}>
          {ui(onAsk ? "초안 저장 및 검토" : "편집 사본 저장")}
        </Button>
        {onAsk && draft && <Button asChild variant="outline">
          <a href={draftDownload(room, draft)} download>{ui("저장된 편집 사본 받기")}</a>
        </Button>}
        {onAsk && <Button disabled={!ready || busy || editing || unapplied || (!draft && !dirty)}
          variant="outline" onClick={() => void commit(true)}>{ui("선택한 셀을 AI에 요청")}</Button>}
      </div>
      {draft && !dirty && <p role="status">{ui("초안 저장됨")}</p>}
    </section>
  );
}
