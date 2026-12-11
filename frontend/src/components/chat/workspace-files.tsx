"use client";

import { useState } from "react";
import { Download, FileText, RotateCcw } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { fetchChatWorkspace, restoreWorkspaceBackup } from "@/api/workspaces";
import { backupRestoreTarget } from "@/lib/backup-restore";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { Button } from "@/components/ui/button";
import { roomPath, useWorkbenchData } from "@/components/workbench/shared";
import { useAuthStore } from "@/stores";
import { ChatDetailPanel } from "./chat-detail-panel";

export function WorkspaceFiles({
  room,
  invoker,
  onSelect,
  onClose,
  selected,
  selectedSection,
  selectedDir = "",
  docked,
  width,
}: {
  room: string;
  invoker: HTMLElement | null;
  onSelect: (
    filename: string,
    invoker: HTMLElement,
    section?: "files" | "downloads",
    dir?: string,
  ) => void;
  onClose: () => void;
  selected?: string;
  selectedSection?: "files" | "downloads";
  /** Folder under `files/` of the selected file ("" at the top level). */
  selectedDir?: string;
  docked: boolean;
  width: number;
}) {
  const ui = useWorkspaceText();
  const userId = useAuthStore((state) => state.user?.id);
  const files = useWorkbenchData<{ items: { name: string }[] }>(roomPath(room) + "/workspace", 4000);
  const chatWs = useQuery({
    queryKey: ["workbench", userId, "chat-workspace", room],
    queryFn: ({ signal }) => fetchChatWorkspace(room, signal),
    staleTime: 10_000,
    refetchOnMount: "always",
    retry: false,
  });

  const legacyRows = files.data?.items ?? [];
  const wsFiles = chatWs.data?.files ?? [];
  const wsDownloads = chatWs.data?.downloads ?? [];
  const wsBackups = chatWs.data?.backups ?? [];
  const [backupNotice, setBackupNotice] = useState<string | null>(null);
  const hasSplitSections =
    chatWs.isSuccess && (wsFiles.length > 0 || wsDownloads.length > 0 || wsBackups.length > 0);
  const isEmpty =
    files.isSuccess &&
    !legacyRows.length &&
    !wsFiles.length &&
    !wsDownloads.length &&
    !wsBackups.length;

  return (
    <ChatDetailPanel pane="files" title={ui("작업 파일")} closeLabel={ui("작업 파일 닫기")}
      panelId="workspace-files" invoker={invoker} docked={docked} width={width} onClose={onClose}>
      <div className="min-h-0 min-w-0 flex-1 overflow-auto overscroll-contain p-2 space-y-3">
        {files.isPending && !hasSplitSections && (
          <p role="status" className="text-meta text-muted-foreground p-2">{ui("Loading…")}</p>
        )}
        {files.isError && !hasSplitSections && (
          <Button type="button" variant="ghost" size="sm" onClick={() => void files.refetch()}>
            {ui("작업 파일 다시 불러오기")}
          </Button>
        )}
        {isEmpty && (
          <p className="text-meta text-muted-foreground p-2">{ui("이 대화에 작업 파일이 없습니다.")}</p>
        )}

        {hasSplitSections ? (
          <>
            <section aria-label={ui("작업 파일")}>
              <h3 className="text-meta text-muted-foreground px-2 pb-1 font-medium">
                {ui("작업 파일")} (files)
              </h3>
              {wsFiles.length === 0 ? (
                <p className="text-meta text-muted-foreground px-2 py-1">{ui("없음")}</p>
              ) : (
                <ul>
                  {wsFiles.map((file) => {
                    const dir = file.dir ?? "";
                    const path = dir ? `${dir}/${file.name}` : file.name;
                    const current =
                      selected === file.name &&
                      (selectedSection === undefined || selectedSection === "files") &&
                      selectedDir === dir;
                    return (
                      <li key={`f:${path}`}>
                        <Button
                          type="button"
                          variant={current ? "secondary" : "ghost"}
                          size="sm"
                          className="w-full min-w-0 justify-start gap-2"
                          aria-current={current || undefined}
                          title={path}
                          onClick={(event) => onSelect(file.name, event.currentTarget, "files", dir)}
                        >
                          <FileText aria-hidden="true" />
                          <span className="truncate">{path}</span>
                        </Button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>
            <section aria-label={ui("내보낸 파일")}>
              <h3 className="text-meta text-muted-foreground px-2 pb-1 font-medium">
                {ui("내보낸 파일")} (downloads)
              </h3>
              {wsDownloads.length === 0 ? (
                <p className="text-meta text-muted-foreground px-2 py-1">{ui("없음")}</p>
              ) : (
                <ul>
                  {wsDownloads.map((file) => (
                    <li key={`d:${file.name}`}>
                      <Button
                        type="button"
                        variant={
                          selected === file.name && selectedSection === "downloads"
                            ? "secondary"
                            : "ghost"
                        }
                        size="sm"
                        className="w-full min-w-0 justify-start gap-2"
                        aria-current={
                          (selected === file.name && selectedSection === "downloads") || undefined
                        }
                        title={file.name}
                        onClick={(event) => onSelect(file.name, event.currentTarget, "downloads")}
                      >
                        <Download aria-hidden="true" />
                        <span className="truncate">{file.name}</span>
                      </Button>
                    </li>
                  ))}
                </ul>
              )}
            </section>
            {wsBackups.length > 0 && (
              <section aria-label={ui("백업 파일")}>
                <h3 className="text-meta text-muted-foreground px-2 pb-1 font-medium">
                  {ui("백업 파일")} (files/backups)
                </h3>
                {backupNotice && (
                  <p role="status" className="text-meta text-muted-foreground px-2 pb-1">
                    {backupNotice}
                  </p>
                )}
                <ul>
                  {wsBackups.map((bk) => (
                    <li key={`b:${bk.name}`} className="flex items-center justify-between gap-1 px-2 py-1">
                      <span
                        className="text-meta truncate"
                        title={`${bk.name} → ${backupRestoreTarget(bk)}`}
                      >
                        {bk.name}
                      </span>
                      <Button
                        type="button"
                        size="compact"
                        variant="ghost"
                        onClick={() => {
                          const target = backupRestoreTarget(bk);
                          void restoreWorkspaceBackup(room, bk.name, target)
                            .then(() => {
                              setBackupNotice(ui("{0}을 원본으로 복원했습니다", [target]));
                              void chatWs.refetch();
                            })
                            .catch((err) =>
                              setBackupNotice(
                                err instanceof Error
                                  ? ui(err.message)
                                  : ui("원본으로 복원하지 못했습니다."),
                              ),
                            );
                        }}
                      >
                        <RotateCcw aria-hidden="true" className="size-3" />
                        {ui("원본으로 복원")}
                      </Button>
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </>
        ) : (
          <ul>
            {legacyRows.map((file) => (
              <li key={file.name}>
                <Button
                  type="button"
                  variant={selected === file.name ? "secondary" : "ghost"}
                  size="sm"
                  className="w-full min-w-0 justify-start gap-2"
                  aria-current={selected === file.name || undefined}
                  title={file.name}
                  onClick={(event) => onSelect(file.name, event.currentTarget)}
                >
                  <FileText aria-hidden="true" />
                  <span className="truncate">{file.name}</span>
                </Button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </ChatDetailPanel>
  );
}
