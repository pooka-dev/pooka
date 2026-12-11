"use client";

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ChevronDown, ExternalLink, Folder, FolderOpen, RotateCcw } from "lucide-react";
import {
  fetchChatWorkspace,
  fetchRecentWorkspaces,
  switchChatWorkspace,
  type ChatWorkspaceSwitchResult,
} from "@/api/workspaces";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { chooseDesktopFolder, hasDesktopFolderBridge, openDesktopFolder } from "@/lib/desktop-folders";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { useAuthStore } from "@/stores";

const CLOUD_SYNC_PATH_RE =
  /(?:icloud|mobile documents|clouddocs|dropbox|onedrive|google\s*drive|my drive|box sync|pcloud)/i;

function isLikelyCloudSyncPath(folderPath: string): boolean {
  return CLOUD_SYNC_PATH_RE.test(folderPath);
}

interface WorkspaceChipProps {
  room: string | null;
  disabled: boolean;
  /** Selected folder path before the first message creates a room (F11.7). */
  pendingPath?: string | null;
  onPendingPathChange?: (path: string | null) => void;
}

export function WorkspaceChip({
  room,
  disabled,
  pendingPath = null,
  onPendingPathChange,
}: WorkspaceChipProps) {
  const ui = useWorkspaceText();
  const userId = useAuthStore((state) => state.user?.id);
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [pendingCloudPath, setPendingCloudPath] = useState<string | null>(null);
  const [notice, setNotice] = useState<{
    result: ChatWorkspaceSwitchResult;
  } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const wsQuery = useQuery({
    queryKey: ["workbench", userId, "chat-workspace", room],
    enabled: Boolean(room),
    queryFn: ({ signal }) => fetchChatWorkspace(room!, signal),
    staleTime: 10_000,
    retry: false,
  });

  const recentQuery = useQuery({
    queryKey: ["workbench", userId, "workspaces/recent"],
    enabled: open,
    queryFn: ({ signal }) => fetchRecentWorkspaces(signal),
    staleTime: 10_000,
    retry: false,
  });

  const switchMut = useMutation({
    mutationFn: (body: { path?: string; use_default?: boolean; confirm_cloud_sync?: boolean }) =>
      switchChatWorkspace(room!, body),
    onMutate: () => {
      setError(null);
    },
    onSuccess: (res) => {
      setError(null);
      setOpen(false);
      setNotice({ result: res });
      queryClient.setQueryData(["workbench", userId, "chat-workspace", room], res.workspace);
      void queryClient.invalidateQueries({ queryKey: ["workbench", userId, "workspaces/recent"] });
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
    },
    onError: (err: unknown) => {
      const code =
        err instanceof Error && "code" in err ? (err as { code?: string }).code : undefined;
      if (code === "CLOUD_SYNC_CONFIRM_REQUIRED" && switchMut.variables?.path) {
        setPendingCloudPath(switchMut.variables.path);
        return;
      }
      setError(
        err instanceof Error
          ? ui(err.message)
          : ui("이 폴더는 워크스페이스로 선택할 수 없습니다"),
      );
    },
  });

  // F11.4: auto-dismiss workspace switch notice after 5 seconds.
  useEffect(() => {
    if (!notice) return;
    const id = window.setTimeout(() => setNotice(null), 5000);
    return () => window.clearTimeout(id);
  }, [notice]);

  const ws = wsQuery.data;
  const pendingName = pendingPath
    ? pendingPath.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || pendingPath
    : null;
  const label = room
    ? ws?.is_custom
      ? ws.name
      : ui("기본 워크스페이스")
    : pendingName ?? ui("기본 워크스페이스");

  function selectPendingPath(chosen: string) {
    if (isLikelyCloudSyncPath(chosen)) {
      setPendingCloudPath(chosen);
      return;
    }
    onPendingPathChange?.(chosen);
    setOpen(false);
  }

  async function handlePickFolder() {
    let chosen: string | null = null;
    if (hasDesktopFolderBridge()) {
      chosen = await chooseDesktopFolder(ws?.path ?? pendingPath ?? undefined);
    } else if (typeof window !== "undefined") {
      chosen = window.prompt(ui("다른 폴더 고르기…"), ws?.path ?? pendingPath ?? "")?.trim() || null;
    }
    if (!chosen) return;
    if (!room) {
      selectPendingPath(chosen);
      return;
    }
    switchMut.mutate({ path: chosen });
  }

  return (
    <>
      <Popover
        open={open}
        onOpenChange={(nextOpen) => {
          setOpen(nextOpen);
          if (!nextOpen) setError(null);
        }}
      >
        <PopoverTrigger asChild>
          <Button
            type="button"
            size="compact"
            variant="ghost"
            disabled={disabled || switchMut.isPending}
            title={disabled ? ui("응답이 끝난 뒤 바꿀 수 있습니다") : ws?.path}
            aria-label={`${ui("워크스페이스 · 이 대화")}: ${label}`}
            className="max-w-48 min-w-0 pointer-coarse:min-h-11"
          >
            <Folder aria-hidden="true" className="size-3.5 shrink-0" />
            <span className="truncate">{label}</span>
            <ChevronDown aria-hidden="true" className="shrink-0" />
          </Button>
        </PopoverTrigger>
        <PopoverContent
          side="top"
          align="start"
          aria-label={ui("워크스페이스 · 이 대화")}
          className="grid w-72 max-w-[var(--radix-popover-content-available-width)] gap-1 p-2"
        >
          <p className="text-meta text-muted-foreground px-2 py-1 font-medium">
            {ui("워크스페이스 · 이 대화")}
          </p>
          <button
            type="button"
            disabled={disabled || switchMut.isPending}
            onClick={() => {
              if (!room) {
                onPendingPathChange?.(null);
                setOpen(false);
                return;
              }
              switchMut.mutate({ use_default: true });
            }}
            className="hover:bg-muted flex min-h-9 items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left"
          >
            <span className="text-body truncate">{ui("기본 워크스페이스")}</span>
            {((room && ws && !ws.is_custom) || (!room && !pendingPath)) && (
              <Check aria-hidden="true" className="size-4 shrink-0" />
            )}
          </button>

          {(recentQuery.data?.items.length ?? 0) > 0 && (
            <div className="border-workspace-divider mt-1 border-t pt-1">
              <p className="text-meta text-muted-foreground px-2 py-1 font-medium">
                {ui("최근 워크스페이스")}
              </p>
              {recentQuery.data?.items.map((item) => (
                <button
                  key={item.path}
                  type="button"
                  disabled={disabled || switchMut.isPending}
                  onClick={() => {
                    if (!room) {
                      selectPendingPath(item.path);
                      return;
                    }
                    switchMut.mutate({ path: item.path });
                  }}
                  className="hover:bg-muted flex min-h-9 w-full items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left"
                >
                  <span className="min-w-0 flex-1">
                    <span className="text-body block truncate font-medium">{item.name}</span>
                    <span className="text-meta text-muted-foreground block">
                      {ui("대화 {0}개", [item.chat_count])}
                    </span>
                  </span>
                  {(ws?.path === item.path || (!room && pendingPath === item.path)) && (
                    <Check aria-hidden="true" className="size-4 shrink-0" />
                  )}
                </button>
              ))}
            </div>
          )}

          <div className="border-workspace-divider mt-1 grid gap-1 border-t pt-1">
            <Button
              type="button"
              size="compact"
              variant="ghost"
              className="justify-start"
              disabled={disabled || switchMut.isPending}
              onClick={() => void handlePickFolder()}
            >
              <FolderOpen aria-hidden="true" className="size-3.5" />
              {ui("다른 폴더 고르기…")}
            </Button>
            {ws?.path && hasDesktopFolderBridge() && (
              <Button
                type="button"
                size="compact"
                variant="ghost"
                className="justify-start"
                onClick={() => void openDesktopFolder(ws.path)}
              >
                <ExternalLink aria-hidden="true" className="size-3.5" />
                {ui("폴더 열기")}
              </Button>
            )}
          </div>
          {error && (
            <p role="alert" className="text-meta text-status-danger px-2 pt-1">
              {error}
            </p>
          )}
        </PopoverContent>
      </Popover>

      {error && !open && (
        <p role="alert" className="text-meta text-status-danger">
          {error}
        </p>
      )}

      {ws?.fell_back_to_default && (
        <span role="status" className="text-meta text-status-warning">
          {ui("선택한 워크스페이스 폴더에 접근할 수 없어 기본 워크스페이스로 전환했습니다")}
        </span>
      )}

      {notice && (
        <div
          role="status"
          className="text-meta text-muted-foreground flex flex-wrap items-center gap-2"
        >
          <span>
            {ui('워크스페이스를 "{0}"(으)로 바꿨습니다', [notice.result.workspace.name])} ·{" "}
            {notice.result.was_shared
              ? ui("이 대화의 기록과 작업 파일만 옮겼습니다")
              : ui("이 대화의 파일을 모두 옮겼습니다")}
          </span>
          {notice.result.previous_path && (
            <Button
              type="button"
              size="compact"
              variant="ghost"
              onClick={() => {
                const prev = notice.result;
                setNotice(null);
                switchMut.mutate(
                  prev.previous_is_custom && prev.previous_path
                    ? { path: prev.previous_path, confirm_cloud_sync: true }
                    : { use_default: true },
                );
              }}
            >
              <RotateCcw aria-hidden="true" className="size-3" />
              {ui("되돌리기")}
            </Button>
          )}
        </div>
      )}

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
          if (!room) {
            onPendingPathChange?.(target);
            setOpen(false);
            return;
          }
          switchMut.mutate({ path: target, confirm_cloud_sync: true });
        }}
      />
    </>
  );
}
