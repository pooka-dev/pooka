"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { readRunnerUsage, type UsageEngine, type UsageWindow } from "@/api/runner-usage";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { useAuthStore } from "@/stores";
import { Notice, hintClass } from "./shared";

const POLL_MS = 5 * 60_000;
const storageKey = (engine: UsageEngine) => `pooka.runner-usage.${engine}`;

const windowNames: Record<string, string> = {
  session: "현재 세션",
  "week-all-models": "이번 주 (전체 모델)",
  "primary-5h": "5시간 한도",
  "secondary-weekly": "이번 주 한도",
  "primary-30d": "30일 한도",
};

function readEnabled(engine: UsageEngine): boolean {
  try {
    return window.localStorage.getItem(storageKey(engine)) !== "off";
  } catch {
    return true;
  }
}

function saveEnabled(engine: UsageEngine, enabled: boolean) {
  try {
    window.localStorage.setItem(storageKey(engine), enabled ? "on" : "off");
  } catch {
    // Storage can be unavailable; the switch still works for this session.
  }
}

/**
 * Plan usage of the runner's active account, as in Orca's "check usage periodically" setting. It is
 * read with the CLI's own command, which makes no model request, and only while this panel is open.
 */
export function RunnerUsagePanel({ engine, label, account }: {
  engine: UsageEngine;
  label: string;
  /** The active account; a switch reads that account's usage instead of showing the previous one. */
  account?: string | null;
}) {
  const ui = useWorkspaceText();
  const userId = useAuthStore((state) => state.user?.id);
  const client = useQueryClient();
  const [enabled, setEnabled] = useState(() => readEnabled(engine));
  const [refreshing, setRefreshing] = useState(false);
  const [refreshError, setRefreshError] = useState<unknown>(null);
  const key = ["runner-usage", userId, engine, account ?? "system"];
  const usage = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => readRunnerUsage(engine, false, signal),
    enabled,
    refetchInterval: enabled ? POLL_MS : false,
    refetchOnWindowFocus: false,
    staleTime: 60_000,
    retry: false,
  });
  // Fresh data from a later poll replaces an earlier manual-check error.
  const updatedAt = usage.dataUpdatedAt;
  useEffect(() => { setRefreshError(null); }, [updatedAt]);
  const refresh = async () => {
    setRefreshing(true);
    setRefreshError(null);
    try {
      client.setQueryData(key, await readRunnerUsage(engine, true));
    } catch (error) {
      setRefreshError(error);
    } finally {
      setRefreshing(false);
    }
  };
  const name = (window: UsageWindow) => {
    const known = windowNames[window.id];
    if (known) return ui(known);
    return window.label.charAt(0).toUpperCase() + window.label.slice(1);
  };
  const resets = (window: UsageWindow) => {
    if (window.resets_at) {
      return ui("{0} 초기화", [new Date(window.resets_at).toLocaleString(ui.locale === "en" ? "en-US" : "ko-KR", {
        month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
      })]);
    }
    return window.resets_text ? ui("{0} 초기화", [window.resets_text]) : null;
  };

  return (
    <section className="space-y-2" aria-label={ui("{0} 사용량", [label])}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <label className="flex items-center gap-2 font-medium">
          <Switch checked={enabled} onCheckedChange={(next) => { setEnabled(next); saveEnabled(engine, next); }}
            aria-label={ui("{0} 사용량 주기적 조회", [label])} />
          {ui("{0} 사용량 주기적 조회", [label])}
        </label>
        {enabled && (
          <Button type="button" size="compact" variant="ghost" disabled={refreshing || usage.isFetching}
            onClick={() => void refresh()}>{ui("지금 확인")}</Button>
        )}
      </div>
      {enabled && usage.isPending && <p role="status" className={hintClass}>{ui("사용량을 확인하고 있습니다…")}</p>}
      {enabled && usage.data && !usage.data.available && usage.data.detail && (
        <p role="status" className={hintClass}>{ui(usage.data.detail)}</p>
      )}
      {enabled && usage.data?.available && (
        <ul className="space-y-2">
          {usage.data.windows.map((window) => (
            <li key={window.id} className="space-y-1" data-testid={`runner-usage-${engine}-${window.id}`}>
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <span>{name(window)}</span>
                <span className="text-muted-foreground tabular-nums">
                  {ui("{0}% 사용", [window.used_percent])}{resets(window) ? ` · ${resets(window)}` : ""}
                </span>
              </div>
              <div className="bg-muted h-1.5 overflow-hidden rounded-full" role="progressbar"
                aria-label={name(window)} aria-valuemin={0} aria-valuemax={100} aria-valuenow={window.used_percent}
                aria-valuetext={[ui("{0}% 사용", [window.used_percent]), resets(window)].filter(Boolean).join(" · ")}>
                <div className="bg-primary h-full" style={{ width: `${window.used_percent}%` }} />
              </div>
            </li>
          ))}
        </ul>
      )}
      {!enabled && <p className={hintClass}>{ui("켜면 이 화면을 연 동안 5분마다 사용량을 확인합니다. 모델 요청은 보내지 않습니다.")}</p>}
      <Notice error={refreshError ?? usage.error} />
    </section>
  );
}
