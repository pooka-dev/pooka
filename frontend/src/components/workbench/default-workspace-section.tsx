"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, Folder } from "lucide-react";
import { fetchDefaultWorkspace, updateDefaultWorkspace } from "@/api/workspaces";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Notice, hintClass, sectionClass, selectClass } from "@/components/workbench/shared";
import { chooseDesktopFolder, hasDesktopFolderBridge, openDesktopFolder } from "@/lib/desktop-folders";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { useAuthStore } from "@/stores";
import { useCliRunGuardStore } from "@/stores/cli-run-guard-store";

function formatBytes(bytes: number): string {
  if (bytes >= 1_000_000_000) return `${(bytes / 1_000_000_000).toFixed(1)} GB`;
  if (bytes >= 1_000_000) return `${(bytes / 1_000_000).toFixed(1)} MB`;
  if (bytes >= 1_000) return `${(bytes / 1_000).toFixed(1)} KB`;
  return `${bytes} B`;
}

export function DefaultWorkspaceSection() {
  const ui = useWorkspaceText();
  const userId = useAuthStore((state) => state.user?.id);
  const blockedByRun = useCliRunGuardStore((state) => state.busy);
  const queryClient = useQueryClient();
  const [pendingCloudPath, setPendingCloudPath] = useState<string | null>(null);

  const query = useQuery({
    queryKey: ["workbench", userId, "workspaces/default"],
    queryFn: ({ signal }) => fetchDefaultWorkspace(signal),
    staleTime: 10_000,
    retry: false,
  });

  const mut = useMutation({
    mutationFn: updateDefaultWorkspace,
    onSuccess: (data) => {
      queryClient.setQueryData(["workbench", userId, "workspaces/default"], data);
    },
    onError: (err: unknown) => {
      const code =
        err instanceof Error && "code" in err ? (err as { code?: string }).code : undefined;
      if (code === "CLOUD_SYNC_CONFIRM_REQUIRED" && mut.variables?.path) {
        setPendingCloudPath(mut.variables.path);
      }
    },
  });

  const info = query.data;

  async function handleChangeFolder() {
    let chosen: string | null = null;
    if (hasDesktopFolderBridge()) {
      chosen = await chooseDesktopFolder(info?.path);
    } else if (typeof window !== "undefined") {
      chosen = window.prompt(ui("기본 워크스페이스"), info?.path ?? "")?.trim() || null;
    }
    if (!chosen) return;
    mut.mutate({ path: chosen });
  }

  return (
    <section className={sectionClass} aria-label={ui("기본 워크스페이스")}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Folder aria-hidden="true" className="size-4 shrink-0" />
          <h3 className="text-body font-semibold">{ui("기본 워크스페이스")}</h3>
        </div>
        <div className="flex items-center gap-1.5">
          {info?.path && hasDesktopFolderBridge() && (
            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={() => void openDesktopFolder(info.path)}
            >
              <ExternalLink aria-hidden="true" className="size-3.5" />
              {ui("폴더 열기")}
            </Button>
          )}
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={blockedByRun || mut.isPending}
            title={blockedByRun ? ui("실행 중인 응답이 끝난 뒤 바꿀 수 있습니다") : undefined}
            onClick={() => void handleChangeFolder()}
          >
            {mut.isPending ? ui("워크스페이스를 옮기는 중…") : ui("변경")}
          </Button>
        </div>
      </div>

      <p className={hintClass}>
        {ui(
          "모든 대화의 기본값입니다. 대화마다 폴더를 만들고, 채팅의 📁 칩에서 대화별로 다른 폴더를 고를 수 있습니다.",
        )}
      </p>

      {info && (
        <div className="grid gap-3">
          <p className="text-meta bg-muted rounded-md px-3 py-2 font-mono break-all">
            {info.path}
          </p>
          {!info.accessible && (
            <p role="alert" className="text-meta text-status-danger">
              {ui("기본 워크스페이스에 접근할 수 없습니다 · 위치 변경")}
            </p>
          )}

          <div className="border-workspace-divider grid gap-2 border-t pt-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="text-body font-medium">
                  {ui("files")} · {formatBytes(info.files_bytes)}
                </p>
                <p className={hintClass}>
                  {ui("작업 파일 · 가득 차면 오래 안 쓴 파일부터 자동으로 지웁니다")}
                </p>
              </div>
              <label className="flex items-center gap-2">
                <span className="text-meta text-muted-foreground">
                  {ui("상한 {0}", [formatBytes(info.files_limit_bytes)])}
                </span>
                <select
                  aria-label={ui("files")}
                  className={`${selectClass} w-auto`}
                  value={info.files_limit_bytes}
                  disabled={mut.isPending}
                  onChange={(e) =>
                    mut.mutate({ files_limit_bytes: Number(e.target.value) })
                  }
                >
                  {info.allowed_limits.map((limit) => (
                    <option key={limit} value={limit}>
                      {formatBytes(limit)}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            {info.protected_over_limit && (
              <p role="alert" className="text-meta text-status-warning">
                {ui("보호 대상 파일만으로 files 상한을 넘었습니다. 상한을 늘려 주세요.")}
              </p>
            )}
          </div>

          <div className="border-workspace-divider border-t pt-2">
            <p className="text-body font-medium">
              {ui("downloads")} · {formatBytes(info.downloads_bytes)}
            </p>
            <p className={hintClass}>{ui("내보낸 최종본 · 자동으로 지우지 않음")}</p>
          </div>
        </div>
      )}

      {(() => {
        const errCode =
          mut.error instanceof Error && "code" in mut.error
            ? (mut.error as { code?: string }).code
            : undefined;
        const displayError =
          errCode === "CLOUD_SYNC_CONFIRM_REQUIRED" ? query.error : (mut.error ?? query.error);
        return <Notice error={displayError} />;
      })()}

      <ConfirmDialog
        open={Boolean(pendingCloudPath)}
        onOpenChange={(isOpen) => {
          if (!isOpen) setPendingCloudPath(null);
        }}
        title={ui("동기화되는 폴더입니다")}
        description={ui("이 폴더는 동기화되어 원본 파일이 기기 밖으로 나갈 수 있습니다.")}
        cancelLabel={ui("취소")}
        confirmLabel={ui("이 폴더 사용")}
        onConfirm={() => {
          if (!pendingCloudPath) return;
          const target = pendingCloudPath;
          setPendingCloudPath(null);
          mut.mutate({ path: target, confirm_cloud_sync: true });
        }}
      />
    </section>
  );
}
