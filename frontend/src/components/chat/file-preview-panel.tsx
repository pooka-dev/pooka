"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useEffect, useState } from "react";
import dynamic from "next/dynamic";
import { Download, PanelRight, Pencil } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/workbench/shared";
import { draftDownload } from "@/api/document-editor";
import { useWorkspaceWorkbook } from "@/domain/documents/editor";
import { useFilePreviewStore } from "@/stores";
import type { WorkspacePreview } from "@/stores/file-preview-store";
import { getFileUrl } from "@/lib/file-api";
import { workspaceFileUrl, workspacePreviewUrl } from "@/lib/a2ui-protocol";
import type { ChatMessageFile } from "@/types";
import { ChatDetailPanel } from "./chat-detail-panel";
import { FilePreviewCard, extOf, previewKind } from "./file-preview-card";

const WorkbookEditor = dynamic(() =>
  import("@/components/workbench/workbook-editor").then((module) => module.WorkbookEditor),
);
const HancomPreview = dynamic(() =>
  import("@/components/workbench/hancom-preview").then((module) => module.HancomPreview),
);

type PanelPlacement = { docked: boolean; width: number; onShowFiles?: () => void };

export function FilePreviewPanel({ roomId, ...placement }: { roomId: string | null } & PanelPlacement) {
  const file = useFilePreviewStore((state) => state.file);
  const workspace = useFilePreviewStore((state) => state.workspace);
  const invoker = useFilePreviewStore((state) => state.invoker);
  if (!file && (!workspace || roomId !== workspace.roomId)) return null;
  return (
    <Artifact key={file?.id ?? [workspace?.roomId, workspace?.filename].join("/")}
      roomId={roomId} file={file} workspace={workspace} invoker={invoker} {...placement}
    />
  );
}

function Artifact({ roomId, file, workspace, invoker, onShowFiles, ...placement }: {
  roomId: string | null;
  file: ChatMessageFile | null;
  workspace: WorkspacePreview | null;
  invoker: HTMLElement | null;
} & PanelPlacement) {
  const ui = useWorkspaceText();
  const dirty = useFilePreviewStore((state) => state.previewDirty);
  const generation = useFilePreviewStore((state) => state.previewGeneration);
  const setDirty = useFilePreviewStore((state) => state.setDirty);
  const [editing, setEditing] = useState(false);
  const [localWorkbook, setLocalWorkbook] = useState<string>();
  const [draft, setDraft] = useState<string | null>(null);
  const filename = workspace?.filename ?? file!.filename;
  const ext = extOf(filename);
  const kind = previewKind(file?.mime_type, ext);
  const original = workspace
    ? workspaceFileUrl(workspace.roomId, filename)
    : getFileUrl(file!.id) + "?disposition=attachment";
  const renderedWorkspace = workspace && ["docx", "pptx", "xlsx", "html"].includes(ext ?? "");
  const textPreview = ["text", "markdown", "code", "csv", "json"].includes(kind);
  const url = workspace
    ? renderedWorkspace ? workspacePreviewUrl(workspace.roomId, filename)
      : kind === "pdf" ? original + "?inline=pdf"
        : textPreview ? original + "?preview=text" : original
    : getFileUrl(file!.id);
  const download = draft && roomId ? draftDownload(roomId, draft) : original;
  const workbook = file?.id ?? localWorkbook;
  const canEdit = !!roomId && ext === "xlsx";
  const importWorkbook = useWorkspaceWorkbook((id) => {
    setLocalWorkbook(id);
    setEditing(true);
  });

  useEffect(() => {
    if (!dirty) return;
    const preventClose = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", preventClose);
    return () => window.removeEventListener("beforeunload", preventClose);
  }, [dirty]);

  function changeEdit() {
    if (editing) {
      useFilePreviewStore.getState().guard(() => setEditing(false), undefined, "preview");
    } else if (workbook) {
      setEditing(true);
    } else if (workspace) {
      importWorkbook.mutate({ room: workspace.roomId, filename });
    }
  }

  function close() {
    const state = useFilePreviewStore.getState();
    if (!state.previewDirty) {
      state.reset();
      return true;
    }
    state.guard(() => {
      state.reset();
      requestAnimationFrame(() => {
        const target = invoker?.isConnected
          ? invoker
          : document.querySelector<HTMLElement>("[data-chat-room-heading]");
        target?.focus({ preventScroll: true });
      });
    }, undefined, "preview");
    return false;
  }

  return (
    <>
      <ChatDetailPanel
        invoker={invoker}
        title={workspace?.title || filename}
        subtitle={workspace?.title ? filename : undefined}
        panelId="workspace-file-preview"
        {...placement}
        onClose={close}
        closeLabel={ui("미리보기 닫기")}
        actions={
          <>
            {onShowFiles && (
              <Button type="button" variant="ghost" size="icon-sm" onClick={onShowFiles}
                aria-label={ui("작업 파일")} title={ui("작업 파일")}>
                <PanelRight aria-hidden="true" />
              </Button>
            )}
            {canEdit && <Button type="button" variant="ghost" size="sm" aria-pressed={editing}
              disabled={importWorkbook.isPending} onClick={changeEdit}>
              <Pencil aria-hidden="true" />
              {ui("편집")}
            </Button>}
            <Button asChild variant="ghost" size="sm">
              <a href={download} download>
                <Download aria-hidden="true" />
                {ui(draft ? "편집 사본 다운로드" : "원본 다운로드")}
              </a>
            </Button>
          </>
        }
      >
        <Notice error={importWorkbook.error} />
        {editing && roomId && workbook ? (
          <div className="min-h-0 flex-1 overflow-auto p-3">
            <WorkbookEditor key={generation} room={roomId} workbook={workbook} reload={generation}
              headChanging={false} onDirtyChange={setDirty} onDraftChange={setDraft}
            />
          </div>
        ) : renderedWorkspace ? (
          <iframe title={ui("Preview of {0}", [filename])} src={url} sandbox="allow-scripts"
            className="min-h-0 w-full flex-1 bg-white"
          />
        ) : file && roomId && (ext === "hwp" || ext === "hwpx") ? (
          <div className="min-h-0 flex-1 overflow-auto p-3">
            <HancomPreview room={roomId} document={file.id} filename={filename} />
          </div>
        ) : (
          <FilePreviewCard kind={kind} url={url} filename={filename} ext={ext} />
        )}
      </ChatDetailPanel>
    </>
  );
}

export function WorkspaceDiscardPanel() {
  const ui = useWorkspaceText();
  const pending = useFilePreviewStore((state) => state.pending);
  const invoker = useFilePreviewStore((state) => state.pendingFocus);
  if (!pending) return null;
  const stay = () => {
    useFilePreviewStore.getState().stay();
    requestAnimationFrame(() => {
      if (invoker?.getClientRects().length) {
        invoker.focus({ preventScroll: true });
        return;
      }
      const editor = Array.from(document.querySelectorAll<HTMLElement>("#workspace-file-preview h2, #workspace-document h2"))
        .find((node) => node.getClientRects().length);
      (editor ?? document.querySelector<HTMLElement>("[data-chat-room-heading]"))?.focus({ preventScroll: true });
    });
  };
  return (
    <ChatDetailPanel title={ui("저장하지 않은 입력이 있습니다.")} closeLabel={ui("닫기")}
      invoker={invoker} onClose={stay}>
      <div className="min-h-0 space-y-3 overflow-y-auto p-3">
        <p className="text-body">{ui("지금 화면을 벗어나면 저장 전 셀 변경이 사라집니다.")}</p>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" onClick={stay}>{ui("계속 수정")}</Button>
          <Button onClick={() => useFilePreviewStore.getState().discard()}>
            {ui("저장하지 않고 닫기")}
          </Button>
        </div>
      </div>
    </ChatDetailPanel>
  );
}
