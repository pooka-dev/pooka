"use client";

import { useEffect, useRef } from "react";
import { usePathname, useRouter } from "next/navigation";
import { toast } from "sonner";
import { useAnalytics } from "@/domain/analytics/use-analytics";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { useSettingsViewStore } from "@/stores/settings-view-store";

export const USAGE_STATISTICS_FOCUS = "usage-statistics";
// One fixed toast: the notice must not pile up when the app frame mounts again.
const NOTICE_ID = "usage-scope-notice";

/**
 * Tells an installation that agreed to the earlier, shorter list that more items are sent now.
 * It stays until closed; closing or opening settings records it, and only then are the new
 * events sent (PD-50, PD-54).
 */
export function UsageScopeNotice() {
  const ui = useWorkspaceText();
  const { status, scopeNotice } = useAnalytics();
  const toastId = useRef<string | number | null>(null);
  const acknowledged = useRef(false);
  const pending = status?.scope_notice === true;
  const acknowledge = scopeNotice.mutate;
  const pathname = usePathname();
  const router = useRouter();
  const pathRef = useRef(pathname);
  pathRef.current = pathname;

  useEffect(() => {
    if (!pending) {
      if (toastId.current !== null) toast.dismiss(NOTICE_ID);
      toastId.current = null;
      return;
    }
    if (toastId.current !== null) return;
    acknowledged.current = false;
    const done = () => {
      if (acknowledged.current) return;
      acknowledged.current = true;
      acknowledge();
    };
    toastId.current = toast(
      ui(
        "사용 통계 항목이 늘었습니다. 확장 기능 종류별 연동·사용(실행기별), 결과물 내보내기 형식, 권한 단계, 워크스페이스 폴더 종류를 더 보냅니다. 이름·주소·경로는 보내지 않습니다.",
      ),
      {
        id: NOTICE_ID,
        duration: Infinity,
        action: {
          label: ui("설정 열기"),
          onClick: () => {
            done();
            const current = pathRef.current ?? "";
            const settingsPage = current.match(/^(.*?\/settings)(?:\/|$)/);
            if (settingsPage) {
              // Already on a settings page: go to its app section instead of stacking the layer.
              useSettingsViewStore.setState({ focusTarget: USAGE_STATISTICS_FOCUS });
              router.push(`${settingsPage[1]}/app`);
              return;
            }
            useSettingsViewStore.getState().open("app", null, USAGE_STATISTICS_FOCUS);
          },
        },
        cancel: { label: ui("닫기"), onClick: done },
        onDismiss: done,
      },
    );
  }, [pending, acknowledge, router, ui]);

  return null;
}
