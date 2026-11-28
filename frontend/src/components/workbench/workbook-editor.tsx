"use client";

import { useRef, useState } from "react";
import dynamic from "next/dynamic";
import { Button } from "@/components/ui/button";
import { draftDownload } from "@/api/document-editor";
import { useEditor, useSaveEditor } from "@/domain/documents/editor";
import { getFileUrl } from "@/lib/file-api";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { Notice, sectionClass, type DocumentRun } from "./shared";
import type { EditorSelection, GridHandle } from "./workbook-grid";

const Grid = dynamic(() => import("./workbook-grid"), { ssr: false });

export type EditorRequest = EditorSelection & { edit_id: string; book: { id: string; filename: string } };

export function WorkbookEditor({ room, workbook, onSaved, onAsk, onClose, onDirtyChange }: {
  room: string;
  workbook: string;
  onSaved: (run: DocumentRun) => void;
  onAsk: (request: EditorRequest) => void;
  onClose: () => void;
  onDirtyChange: (dirty: boolean) => void;
}) {
  const ui = useWorkspaceText();
  const query = useEditor(room, workbook);
  const save = useSaveEditor(room, workbook);
  const grid = useRef<GridHandle | undefined>(undefined);
  const [ready, setReady] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [closing, setClosing] = useState(false);
  const [saved, setSaved] = useState<string | null>();
  const [error, setError] = useState<unknown>();
  const data = query.data;
  const draft = saved ?? data?.edit_id;
  async function commit(ask = false) {
    if (!grid.current || !data) return;
    setError(undefined);
    try {
      const target = ask ? grid.current.selection() : undefined;
      if (ask && !target) throw new Error(ui("AI에 요청할 셀 하나를 선택하세요."));
      let revision = draft;
      if (dirty || !draft) {
        const changes = grid.current.changes();
        if (!changes.length) throw new Error(ui("저장할 변경이 없습니다."));
        const run = await save.mutateAsync({
          changes, base_version_id: data.version, expected_edit_id: draft ?? null,
        });
        revision = run.id;
        setSaved(revision);
        setDirty(false);
        onDirtyChange(false);
        onSaved(run);
      }
      if (target && revision) onAsk({ ...target, edit_id: revision, book: { id: workbook, filename: data.filename } });
    } catch (failure) {
      setError(failure);
    }
  }
  return (
    <section className={sectionClass}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-heading font-semibold">{data?.filename ?? ui("장부 편집")}</h3>
        <Button type="button" variant="ghost" disabled={save.isPending} onClick={() => {
          if (dirty) setClosing(true);
          else onClose();
        }}>{ui("닫기")}</Button>
      </div>
      {closing && <div role="alert" className="flex flex-wrap items-center gap-2">
        <span>{ui("저장하지 않은 입력이 있습니다.")}</span>
        <Button type="button" variant="outline" onClick={() => setClosing(false)}>{ui("계속 수정")}</Button>
        <Button type="button" variant="ghost" onClick={onClose}>{ui("저장하지 않고 닫기")}</Button>
      </div>}
      <Notice error={error ?? query.error} />
      {query.isPending && <p role="status">{ui("장부를 불러오는 중…")}</p>}
      {data && <div inert={save.isPending}>
        <Grid workbook={data} onReady={(value) => { grid.current = value; setReady(!!value); }}
          onDirty={() => { setDirty(true); onDirtyChange(true); }} onError={setError} />
      </div>}
      <div className="flex flex-wrap items-center gap-2">
        <Button asChild variant="outline">
          <a href={getFileUrl(workbook) + "?disposition=attachment"} download>{ui("업로드 원본 받기")}</a>
        </Button>
        <Button disabled={!ready || save.isPending || !dirty} onClick={() => void commit()}>{ui("초안 저장 및 검토")}</Button>
        {draft && <Button asChild variant="outline">
          <a href={draftDownload(room, draft)} download>{ui("저장된 편집 사본 받기")}</a>
        </Button>}
        <Button disabled={!ready || save.isPending || (!draft && !dirty)}
          variant="outline" onClick={() => void commit(true)}>{ui("선택한 셀을 AI에 요청")}</Button>
      </div>
      {draft && !dirty && <p role="status">{ui("초안 저장됨")}</p>}
    </section>
  );
}
