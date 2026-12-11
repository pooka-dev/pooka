"use client";

import { useEffect, useRef } from "react";
import { toast } from "sonner";
import { useExtensionSettings, useUpdateExtensionSettings } from "@/domain/runtime/use-extension-settings";
import { useWorkspaceText } from "@/lib/workspace-copy";

/** Shows the one-time result of removing old-format chat folders, then acknowledges it (PD-42, PD-49). */
export function WorkspaceNotice() {
  const ui = useWorkspaceText();
  const settings = useExtensionSettings();
  const update = useUpdateExtensionSettings();
  const shown = useRef(false);
  const notice = settings.data?.workspace_notice;
  const mutate = update.mutate;

  useEffect(() => {
    if (!notice || shown.current) return;
    shown.current = true;
    if (notice.cleaned > 0) {
      toast(
        notice.cleaned === 1
          ? ui("예전 대화 폴더 1개를 정리했습니다(내보낸 파일 포함)")
          : ui("예전 대화 폴더 {0}개를 정리했습니다(내보낸 파일 포함)", [notice.cleaned]),
      );
    }
    if (notice.failed > 0) {
      toast(
        notice.failed === 1
          ? ui("폴더 1개는 지우지 못해 다음 실행 때 다시 정리합니다")
          : ui("폴더 {0}개는 지우지 못해 다음 실행 때 다시 정리합니다", [notice.failed]),
      );
    }
    mutate({ ack_workspace_notice: true });
  }, [notice, mutate, ui]);

  return null;
}
