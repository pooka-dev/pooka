"use client";

import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Code2,
  Download,
  ExternalLink,
  Play,
  GitCompare,
  Pencil,
  RotateCcw,
  Save,
  X,
} from "lucide-react";
import {
  exportArtifact,
  fetchArtifactDiff,
  fetchArtifactVersion,
  saveArtifactEdit,
  type ArtifactInfo,
} from "@/api/artifacts";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Notice, WorkbenchStatus } from "@/components/workbench/shared";
import { MarkdownContent } from "@/components/chat/markdown-content";
import { PseudonymPreviewText, useRoomPseudonymMap } from "@/components/workbench/pseudonym-hover";
import type { PermissionLevel } from "@/lib/cli-chat-preferences";
import { hasDesktopFolderBridge, openDesktopFolder } from "@/lib/desktop-folders";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { useAuthStore } from "@/stores";
import { useArtifactPanelStore } from "@/stores/artifact-panel-store";
import { prepareReactArtifact } from "@/lib/artifact-runtime";
import { ScriptArtifactView } from "./script-artifact-view";

const STRICT_OFFLINE_CSP =
  '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; img-src data:; font-src data:;">';

/**
 * Inject strict offline CSP into an HTML document while ignoring HTML comments so
 * ``<!-- <head> -->`` cannot bypass CSP enforcement (A12).
 */
export function buildSandboxedHtmlSrcDoc(htmlContent: string): string {
  const tokenRe = /<!--[\s\S]*?-->|<head\b[^>]*>/gi;
  let match: RegExpExecArray | null;
  while ((match = tokenRe.exec(htmlContent)) !== null) {
    if (match[0].startsWith("<!--")) continue;
    const insertAt = match.index + match[0].length;
    return htmlContent.slice(0, insertAt) + STRICT_OFFLINE_CSP + htmlContent.slice(insertAt);
  }
  return `<!doctype html><html><head><meta charset="utf-8">${STRICT_OFFLINE_CSP}</head><body>${htmlContent}</body></html>`;
}

function buildSandboxedSvgSrcDoc(svgContent: string): string {
  return buildSandboxedHtmlSrcDoc(
    `<!doctype html><html><head><meta charset="utf-8"><style>html,body{margin:0;padding:8px;background:#fff;display:flex;justify-content:center;align-items:flex-start}svg{max-width:100%;height:auto}</style></head><body>${svgContent}</body></html>`,
  );
}

interface ArtifactPanelProps {
  room: string;
  artifact: ArtifactInfo;
  permissionLevel: PermissionLevel;
  onClose: () => void;
  onCancelClose?: () => void;
  onRequestRevert?: (promptText: string) => void;
  onDirtyChange?: (dirty: boolean) => void;
  onOpenWorkbook?: () => void;
  /** External close request timestamp (e.g. from ChatDetailPanel close or card toggle) when dirty. */
  externalCloseRequest?: number;
  /** Omit outer header close button when hosted inside ChatDetailPanel. */
  embedded?: boolean;
}

export function ArtifactPanel({
  room,
  artifact,
  permissionLevel,
  onClose,
  onCancelClose,
  onRequestRevert,
  onDirtyChange,
  onOpenWorkbook,
  externalCloseRequest = 0,
  embedded = false,
}: ArtifactPanelProps) {
  const ui = useWorkspaceText();
  const userId = useAuthStore((state) => state.user?.id);
  const queryClient = useQueryClient();
  const [selectedVersion, setSelectedVersion] = useState(artifact.current_version);
  const [comparing, setComparing] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [pendingAction, setPendingAction] = useState<(() => void) | null>(null);
  const [showSource, setShowSource] = useState(false);
  const runsScripts = artifact.kind === "html" || artifact.kind === "react";
  const [exportToast, setExportToast] = useState<{ filename: string; folder: string } | null>(
    null,
  );

  useEffect(() => {
    setSelectedVersion(artifact.current_version);
  }, [artifact.id, artifact.current_version]);

  useEffect(() => {
    setShowSource(false);
  }, [artifact.id, selectedVersion]);

  const versionQuery = useQuery({
    queryKey: ["workbench", userId, "artifact-version", room, artifact.id, selectedVersion],
    queryFn: ({ signal }) => fetchArtifactVersion(room, artifact.id, selectedVersion, signal),
    staleTime: 10_000,
    retry: false,
  });

  const previousVersion = useMemo(() => {
    const earlier = artifact.versions
      .filter((v) => v.version < selectedVersion && !v.evicted)
      .sort((a, b) => b.version - a.version);
    return earlier[0]?.version ?? null;
  }, [artifact.versions, selectedVersion]);

  const isRenderedCompare =
    artifact.kind === "html" || artifact.kind === "svg" || artifact.kind === "react";

  const prevVersionQuery = useQuery({
    queryKey: ["workbench", userId, "artifact-version", room, artifact.id, previousVersion],
    enabled: comparing && isRenderedCompare && previousVersion !== null,
    queryFn: ({ signal }) => fetchArtifactVersion(room, artifact.id, previousVersion!, signal),
    staleTime: 10_000,
    retry: false,
  });

  const diffQuery = useQuery({
    queryKey: [
      "workbench",
      userId,
      "artifact-diff",
      room,
      artifact.id,
      previousVersion,
      selectedVersion,
    ],
    enabled: comparing && !isRenderedCompare && previousVersion !== null,
    queryFn: ({ signal }) =>
      fetchArtifactDiff(room, artifact.id, previousVersion!, selectedVersion, signal),
    staleTime: 10_000,
    retry: false,
  });

  const pseudonymMap = useRoomPseudonymMap(room);

  const saveEditMut = useMutation({
    mutationFn: (content: string) => saveArtifactEdit(room, artifact.id, content),
    onSuccess: (updated) => {
      setEditing(false);
      setSelectedVersion(updated.current_version);
      void queryClient.invalidateQueries({
        queryKey: ["workbench", userId, "room-artifacts", room],
      });
      void queryClient.invalidateQueries({
        queryKey: ["workbench", userId, "chat-workspace", room],
      });
    },
  });

  const exportMut = useMutation({
    mutationFn: async (format?: string) => {
      if (artifact.kind === "react" && (format ?? artifact.export_formats[0]) === "html") {
        // The app builds the offline single file with the bundled runtime (PD-65).
        const prepared = content === null ? null : await prepareReactArtifact(content, true);
        if (!prepared?.ok) throw new Error(ui("결과물 실행 도구를 불러오지 못했습니다"));
        return exportArtifact(room, artifact.id, {
          version: selectedVersion,
          format: "html",
          rendered_html: prepared.document,
        });
      }
      return exportArtifact(room, artifact.id, { version: selectedVersion, format });
    },
    onSuccess: (res) => {
      setExportToast({ filename: res.filename, folder: res.folder });
      void queryClient.invalidateQueries({
        queryKey: ["workbench", userId, "chat-workspace", room],
      });
    },
  });

  const activeVerMeta = artifact.versions.find((v) => v.version === selectedVersion);
  const evicted = versionQuery.data?.evicted || activeVerMeta?.evicted === true;
  const tooLarge = versionQuery.data?.too_large === true;
  const content = versionQuery.data?.content ?? null;
  const hasUnsavedChanges = editing && draft !== (content ?? "");

  useEffect(() => {
    onDirtyChange?.(hasUnsavedChanges);
  }, [hasUnsavedChanges, onDirtyChange]);

  useEffect(() => () => onDirtyChange?.(false), [onDirtyChange]);

  useEffect(() => {
    if (externalCloseRequest > 0) {
      if (hasUnsavedChanges) setPendingAction(() => onClose);
      else onClose();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [externalCloseRequest]);

  function guardDirty(action: () => void) {
    if (hasUnsavedChanges) {
      setPendingAction(() => action);
      return;
    }
    action();
  }

  const isLatest = selectedVersion === artifact.current_version;
  const canRevert =
    selectedVersion < artifact.current_version &&
    !evicted &&
    permissionLevel !== 1 &&
    Boolean(onRequestRevert);

  const isTextEditable =
    isLatest &&
    !evicted &&
    !tooLarge &&
    content !== null &&
    ["markdown", "html", "mermaid", "svg", "react", "text"].includes(artifact.kind);

  const canCompare = previousVersion !== null && !evicted;
  const activeError =
    saveEditMut.error ?? exportMut.error ?? versionQuery.error ?? diffQuery.error ?? prevVersionQuery.error;

  return (
    <aside
      data-artifact-panel
      aria-label={`${ui("결과물")}: ${artifact.title}`}
      className="border-workspace-divider bg-card flex h-full min-h-0 flex-col border-l"
    >
      <header className="border-workspace-divider flex flex-wrap items-center justify-between gap-2 border-b px-3 py-2">
        <div className="flex min-w-0 items-center gap-2">
          <h2 className="text-body truncate font-semibold">{artifact.title}</h2>
          <label className="sr-only" htmlFor={`artifact-ver-${artifact.id}`}>
            {ui("버전")}
          </label>
          <select
            id={`artifact-ver-${artifact.id}`}
            aria-label={ui("버전")}
            value={selectedVersion}
            onChange={(e) => {
              const nextVer = Number(e.target.value);
              guardDirty(() => {
                setSelectedVersion(nextVer);
                setEditing(false);
                setComparing(false);
              });
            }}
            className="border-input bg-card text-meta rounded-md border px-2 py-1"
          >
            {artifact.versions.map((v) => (
              <option key={v.version} value={v.version}>
                v{v.version}
                {v.origin === "user_edit" ? ` · ${ui("사용자 편집")}` : ""}
                {v.evicted ? ` · ${ui("공간 확보로 삭제됨")}` : ""}
              </option>
            ))}
          </select>
        </div>

        <div className="flex flex-wrap items-center gap-1">
          <Button
            type="button"
            size="compact"
            variant={comparing ? "secondary" : "ghost"}
            disabled={!canCompare}
            onClick={() =>
              guardDirty(() => {
                setEditing(false);
                setComparing((prev) => !prev);
              })
            }
          >
            <GitCompare aria-hidden="true" className="size-3.5" />
            {comparing ? ui("비교 끝내기") : ui("비교")}
          </Button>

          {isTextEditable && !editing && (
            <Button
              type="button"
              size="compact"
              variant="ghost"
              onClick={() => {
                setComparing(false);
                setDraft(content ?? "");
                setEditing(true);
              }}
            >
              <Pencil aria-hidden="true" className="size-3.5" />
              {ui("편집")}
            </Button>
          )}

          {runsScripts && !editing && !comparing && content !== null && (
            <Button
              type="button"
              size="compact"
              variant="ghost"
              aria-pressed={showSource}
              onClick={() => setShowSource((on) => !on)}
            >
              {showSource ? (
                <Play aria-hidden="true" className="size-3.5" />
              ) : (
                <Code2 aria-hidden="true" className="size-3.5" />
              )}
              {showSource ? ui("실행 화면") : ui("원문 보기")}
            </Button>
          )}

          {artifact.kind === "xlsx" && isLatest && !evicted && onOpenWorkbook && (
            <Button type="button" size="compact" variant="ghost" onClick={onOpenWorkbook}>
              <Pencil aria-hidden="true" className="size-3.5" />
              {ui("문서 작업")}
            </Button>
          )}

          {editing && (
            <Button
              type="button"
              size="compact"
              disabled={saveEditMut.isPending}
              onClick={() => saveEditMut.mutate(draft)}
            >
              <Save aria-hidden="true" className="size-3.5" />
              {ui("편집 완료 / 저장")}
            </Button>
          )}

          {artifact.export_formats.length <= 1 ? (
            <Button
              type="button"
              size="compact"
              variant="outline"
              disabled={evicted || exportMut.isPending}
              onClick={() => exportMut.mutate(artifact.export_formats[0])}
            >
              <Download aria-hidden="true" className="size-3.5" />
              {ui("내보내기")}
            </Button>
          ) : (
            <div className="flex items-center gap-1">
              {artifact.export_formats.map((fmt) => (
                <Button
                  key={fmt}
                  type="button"
                  size="compact"
                  variant="outline"
                  disabled={evicted || exportMut.isPending}
                  onClick={() => exportMut.mutate(fmt)}
                >
                  <Download aria-hidden="true" className="size-3.5" />
                  {ui("{0}으로 내보내기", [fmt.toUpperCase()])}
                </Button>
              ))}
            </div>
          )}

          {!embedded && (
            <Button
              type="button"
              size="icon-sm"
              variant="ghost"
              aria-label={ui("패널 접기")}
              onClick={() => guardDirty(onClose)}
            >
              <X aria-hidden="true" className="size-4" />
            </Button>
          )}
        </div>
      </header>

      {selectedVersion < artifact.current_version && (
        <div className="border-workspace-divider bg-muted/40 flex flex-wrap items-center justify-between gap-2 border-b px-3 py-1.5">
          <span className="text-meta text-muted-foreground">
            {evicted
              ? ui("공간 확보로 삭제되어 비교하거나 되돌릴 수 없습니다")
              : permissionLevel === 1
                ? ui("읽기만 권한에서는 바꿀 수 없습니다")
                : `v${selectedVersion} / v${artifact.current_version}`}
          </span>
          <Button
            type="button"
            size="compact"
            variant="outline"
            disabled={!canRevert}
            onClick={() =>
              guardDirty(() =>
                onRequestRevert?.(
                  ui("{0}을 v{1}으로 되돌려 줘", [artifact.title, selectedVersion]),
                ),
              )
            }
          >
            <RotateCcw aria-hidden="true" className="size-3.5" />
            {ui("v{0}으로 되돌리기 요청", [selectedVersion])}
          </Button>
        </div>
      )}

      {exportToast && (
        <div
          role="status"
          className="border-workspace-divider bg-status-success/10 flex flex-wrap items-center justify-between gap-2 border-b px-3 py-1.5"
        >
          <span className="text-meta">
            {ui("{0}을 downloads에 저장했습니다", [exportToast.filename])}
          </span>
          {hasDesktopFolderBridge() && (
            <Button
              type="button"
              size="compact"
              variant="ghost"
              onClick={() => void openDesktopFolder(exportToast.folder)}
            >
              <ExternalLink aria-hidden="true" className="size-3.5" />
              {ui("폴더 열기")}
            </Button>
          )}
        </div>
      )}

      {activeError && (
        <div className="px-3 pt-2">
          <Notice error={activeError} />
        </div>
      )}

      <div className="min-h-0 flex-1 overflow-auto p-3">
        {evicted ? (
          <div className="grid gap-2 py-8 text-center">
            <WorkbenchStatus tone="warning">{ui("공간 확보로 삭제됨")}</WorkbenchStatus>
            <p className="text-meta text-muted-foreground">
              {ui("공간 확보로 삭제되어 비교하거나 되돌릴 수 없습니다")}
            </p>
          </div>
        ) : tooLarge ? (
          <p role="status" className="text-meta text-muted-foreground py-8 text-center">
            {ui("미리보기 크기 한도를 넘었습니다")}
          </p>
        ) : comparing && isRenderedCompare && previousVersion !== null ? (
          <div className="grid h-full min-h-72 grid-cols-1 gap-3 md:grid-cols-2">
            <div className="flex min-h-0 flex-col gap-1">
              <span className="text-meta text-muted-foreground">v{previousVersion}</span>
              {artifact.kind === "svg" ? (
                <iframe
                  title={`${artifact.title} v${previousVersion}`}
                  sandbox=""
                  srcDoc={buildSandboxedSvgSrcDoc(prevVersionQuery.data?.content ?? "")}
                  className="min-h-64 w-full flex-1 rounded-md border bg-white"
                />
              ) : (
                <ScriptArtifactView
                  kind={artifact.kind === "react" ? "react" : "html"}
                  source={prevVersionQuery.data?.content ?? ""}
                  title={`${artifact.title} v${previousVersion}`}
                  canFix={false}
                  onFix={() => undefined}
                  onViewSource={() => setComparing(false)}
                  className="min-h-64 w-full flex-1 rounded-md border bg-white"
                />
              )}
            </div>
            <div className="flex min-h-0 flex-col gap-1">
              <span className="text-meta text-muted-foreground">v{selectedVersion}</span>
              {artifact.kind === "svg" ? (
                <iframe
                  title={`${artifact.title} v${selectedVersion}`}
                  sandbox=""
                  srcDoc={buildSandboxedSvgSrcDoc(content ?? "")}
                  className="min-h-64 w-full flex-1 rounded-md border bg-white"
                />
              ) : (
                <ScriptArtifactView
                  kind={artifact.kind === "react" ? "react" : "html"}
                  source={content ?? ""}
                  title={`${artifact.title} v${selectedVersion}`}
                  canFix={false}
                  onFix={() => undefined}
                  onViewSource={() => setComparing(false)}
                  className="min-h-64 w-full flex-1 rounded-md border bg-white"
                />
              )}
            </div>
          </div>
        ) : comparing && diffQuery.data ? (
          <pre className="text-meta overflow-x-auto font-mono whitespace-pre-wrap">
            {diffQuery.data.lines.map((line, i) => (
              <div
                key={i}
                className={
                  line.startsWith("+") && !line.startsWith("+++")
                    ? "bg-status-success/10 text-status-success"
                    : line.startsWith("-") && !line.startsWith("---")
                      ? "bg-status-danger/10 text-status-danger"
                      : ""
                }
              >
                {line}
              </div>
            ))}
          </pre>
        ) : editing ? (
          <textarea
            aria-label={artifact.title}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            className="border-input bg-background text-body h-full min-h-64 w-full resize-none rounded-md border p-3 font-mono"
          />
        ) : runsScripts && content !== null && !showSource ? (
          <ScriptArtifactView
            kind={artifact.kind === "react" ? "react" : "html"}
            source={content}
            title={artifact.title}
            canFix={permissionLevel !== 1}
            onFix={(reason) =>
              useArtifactPanelStore
                .getState()
                .requestFix(
                  ui("결과물 '{0}' v{1}을 고쳐 줘: {2}", [artifact.title, selectedVersion, reason]),
                )
            }
            onViewSource={() => setShowSource(true)}
          />
        ) : artifact.kind === "svg" && content !== null ? (
          <iframe
            title={artifact.title}
            sandbox=""
            srcDoc={buildSandboxedSvgSrcDoc(content)}
            className="h-full min-h-72 w-full rounded-md border bg-white"
          />
        ) : artifact.kind === "markdown" && content !== null ? (
          <div className="text-body min-w-0 break-words">
            <MarkdownContent
              content={content}
              pseudonyms={{
                entries: pseudonymMap.data?.entries ?? [],
                enabled: pseudonymMap.data?.enabled ?? false,
              }}
            />
          </div>
        ) : content !== null ? (
          <pre className="text-body font-sans whitespace-pre-wrap break-words">
            <PseudonymPreviewText
              text={content}
              entries={pseudonymMap.data?.entries ?? []}
              enabled={pseudonymMap.data?.enabled ?? false}
            />
          </pre>
        ) : (
          <p className="text-meta text-muted-foreground">
            {versionQuery.isPending ? "…" : artifact.title}
          </p>
        )}
      </div>

      <ConfirmDialog
        open={pendingAction !== null}
        onOpenChange={(isOpen) => {
          if (!isOpen) {
            setPendingAction(null);
            onCancelClose?.();
          }
        }}
        title={ui("저장하지 않은 편집 내용이 있습니다")}
        description={ui("저장하지 않고 이동하면 지금 편집한 내용이 사라집니다.")}
        confirmLabel={ui("버리고 계속")}
        cancelLabel={ui("취소")}
        onConfirm={() => {
          const run = pendingAction;
          setPendingAction(null);
          setEditing(false);
          run?.();
        }}
      />
    </aside>
  );
}
