"use client";

import { MonitorBrowserSelect, type MonitorBrowser } from "./monitor-browser";
import { BrowserProfileSettings } from "./browser-profiles";
import { CliConnect, isCliAccount } from "./cli-connect";
import { EgoLiteInstall } from "./runner-install";
import { ApiKeyConnect, useApiKeyBridge } from "./api-key-connect";
import { isApiRunner, type ApiRunner } from "@/api/api-keys";
import { UsageStatisticsNote } from "@/components/settings/usage-statistics";
import { useAnalytics } from "@/domain/analytics/use-analytics";
import { apiClient } from "@/lib/api-client";
import { useMutation } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useCompleteDesktopSetup } from "@/domain/desktop/use-complete-desktop-setup";
import { Button } from "@/components/ui/button";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { useAuthStore } from "@/stores";
import type { User } from "@/types";
import { useSetupGuideStore, type SetupGuideStep } from "@/stores/setup-guide-store";
import { ChatDetailPanel, returnPanelFocus } from "@/components/chat/chat-detail-panel";
import { Notice, hintClass, safeLink, type RuntimeInfo } from "./shared";
import { useRuntimeDoctor } from "@/domain/runtime/use-runtime-doctor";

function browserStatus(row: RuntimeInfo) {
  return row.installed ? "감지됨" : "미감지";
}

export function useDesktopShell() {
  const [desktop, setDesktop] = useState(false);
  useEffect(() => setDesktop("agentKitDesktop" in window), []);
  return desktop;
}

/** Settings → Runtime: a launcher that opens the guide in place. */
export function DesktopSetupGuide() {
  const ui = useWorkspaceText();
  const user = useAuthStore((state) => state.user);
  const desktop = useDesktopShell();
  const [opened, setOpened] = useState(false);
  const launcher = useRef<HTMLButtonElement>(null);

  if (!desktop || !user) return null;
  if (!opened) return (
    <Button ref={launcher} variant="outline" onClick={() => setOpened(true)}>
      {ui("시작 가이드 열기")}
    </Button>
  );
  return (
    <section aria-label={ui("시작 가이드")} className="bg-card rounded-card space-y-3 border p-4">
      <SetupGuideSteps user={user} focusOnStart onDone={() => {
        setOpened(false);
        requestAnimationFrame(() => launcher.current?.focus());
      }} />
    </section>
  );
}

/**
 * Chat: the guide opens in the work grid beside the chat, so the composer keeps its place.
 * A new profile sees it once on its own; closing it without finishing keeps it closed on this device.
 */
export function SetupGuidePanel() {
  const ui = useWorkspaceText();
  const user = useAuthStore((state) => state.user);
  const desktop = useDesktopShell();
  const { open, automatic, step, invoker, dismissed, show, close, dismiss } = useSetupGuideStore();
  const firstRun = !!user && !user.onboarding_completed_at && !dismissed.includes(user.id);
  const offered = useRef<string>(undefined);

  useEffect(() => {
    // A guide left open by the previous account in this tab must not carry over.
    if (offered.current !== user?.id) close();
    offered.current = user?.id;
    if (desktop && user && firstRun) show({ automatic: true });
  }, [desktop, user, firstRun, show, close]);

  if (!desktop || !user || !open) return null;
  // The chat hides its opener while the guide is open, so focus returns to it once it is back.
  const opener = () => document.querySelector<HTMLElement>("[data-setup-guide-opener]");
  return (
    <ChatDetailPanel pane="setupGuide"
      title={ui("시작 가이드")}
      closeLabel={ui("시작 가이드 닫기")}
      focusOnOpen={!automatic}
      invoker={invoker}
      returnFocus={opener}
      onClose={() => {
        if (!user.onboarding_completed_at) dismiss(user.id);
        close();
      }}
    >
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4">
        <SetupGuideSteps key={step} user={user} initialStep={step} focusOnStart={!automatic} skipConnected={automatic}
          onDone={() => {
            close();
            requestAnimationFrame(() => returnPanelFocus(invoker, opener));
          }} />
      </div>
    </ChatDetailPanel>
  );
}

function SetupGuideSteps({ user, initialStep = "runner", focusOnStart = false, skipConnected = false, onDone }: {
  user: User;
  initialStep?: SetupGuideStep;
  focusOnStart?: boolean;
  /** Start at the browser step when a chat runner is already connected. */
  skipConnected?: boolean;
  onDone: () => void;
}) {
  const ui = useWorkspaceText();
  const [browserStep, setBrowserStep] = useState(initialStep === "browser");
  const title = useRef<HTMLHeadingElement>(null);
  const doctor = useRuntimeDoctor({ fresh: true });
  const [choice, setChoice] = useState<MonitorBrowser>();
  const browser = choice ?? user.monitor_browser ?? "ego-lite";
  const openChrome = useMutation({ mutationFn: () => apiClient.post("/workbench/runtime/chrome-profile") });
  const complete = useCompleteDesktopSetup();
  const analytics = useAnalytics();
  const [shareUsage, setShareUsage] = useState(false);
  const skipped = useRef(!skipConnected);
  const keysAvailable = useApiKeyBridge();

  useEffect(() => {
    if (focusOnStart) title.current?.focus();
  }, [focusOnStart]);

  useEffect(() => {
    if (skipped.current || !doctor.data) return;
    skipped.current = true;
    if (doctor.data.runtimes.some((row) => (isCliAccount(row.id) || isApiRunner(row.id)) && row.available))
      setBrowserStep(true);
  }, [doctor.data]);

  function changeStep(browser: boolean) {
    setBrowserStep(browser);
    requestAnimationFrame(() => title.current?.focus());
  }

  const rows = doctor.data?.runtimes.filter(r => browserStep ? r.id === browser : isCliAccount(r.id));
  const apiRows = keysAvailable && !browserStep
    ? (doctor.data?.runtimes ?? []).filter((r): r is RuntimeInfo & { id: ApiRunner } => isApiRunner(r.id))
    : [];
  return (
    <>
      <h3 ref={title} tabIndex={-1} className="text-body font-semibold">
        {browserStep ? ui("2/2 · 브라우저 설정") : ui("1/2 · 채팅 실행기 연결")}
      </h3>
      <p className="text-body">{browserStep
        ? ui("웹 예약에는 ego lite를 권장합니다. 새 브라우저 프로필에서는 업무 사이트마다 처음 한 번 직접 로그인하세요. 로그인이 만료되면 해당 회차가 기다립니다.")
        : ui("이 컴퓨터에 Claude Code, Codex 또는 Antigravity CLI를 설치한 뒤 연결을 누르고 사용 중인 계정으로 로그인하세요. 하나만 연결하면 채팅을 시작할 수 있습니다.")}</p>
      {browserStep && <MonitorBrowserSelect value={browser} onChange={setChoice} />}
      {browserStep && browser === "ego-lite" && <BrowserProfileSettings />}
      {browserStep && analytics.status?.available && analytics.status.consent === null && (
        <div className="space-y-1">
          <label className="text-body flex items-start gap-2">
            <input type="checkbox" className="accent-primary mt-1 size-4 shrink-0" checked={shareUsage}
              onChange={(event) => setShareUsage(event.currentTarget.checked)} />
            {ui("사용 통계 보내기(선택)")}
          </label>
          <UsageStatisticsNote />
        </div>
      )}
      {browserStep && browser === "chrome" && <>
        <p className={hintClass}>{ui("Chrome은 창 없이 읽고, 로그인이 필요한 페이지를 만나면 그때만 POOKA 전용 Chrome 창을 띄웁니다. 미리 로그인해 두려면 아래에서 창을 여세요. 새 예약과 에이전트 읽기는 이 프로필을 씁니다.")}</p>
        <Button size="sm" variant="outline" disabled={openChrome.isPending}
          onClick={() => openChrome.mutate()}>{ui("Chrome 업무 프로필 열기")}</Button>
        <Notice error={openChrome.error} />
      </>}
      <Notice error={doctor.error} />
      <div aria-live="polite" className="space-y-2">
        {doctor.isFetching && <p className={hintClass}>{ui("로컬 환경을 확인하고 있습니다…")}</p>}
        {rows?.map(row => {
          if (isCliAccount(row.id)) {
            return (
              <div key={row.id} className="text-body flex flex-wrap items-baseline gap-x-3 gap-y-1">
                <strong>{row.label}</strong>
                <CliConnect runtime={{ ...row, id: row.id }} className="flex-1" />
              </div>
            );
          }
          if (row.id === "ego-lite") {
            return (
              <div key={row.id} className="text-body flex flex-wrap items-baseline gap-x-3 gap-y-1">
                <strong>{row.label}</strong>
                <EgoLiteInstall runtime={row} />
              </div>
            );
          }
          const url = safeLink(row.install_url);
          return (
            <div key={row.id} className="text-body flex flex-wrap items-baseline gap-x-3 gap-y-1">
              <strong>{row.label}</strong>
              <span>{ui(browserStatus(row))}</span>
              {url && !row.available && <a href={url} target="_blank" rel="noreferrer" className="text-link underline">
                {ui("{0} 공식 안내", [row.label])}
              </a>}
            </div>
          );
        })}
      </div>
      {apiRows.length > 0 && (
        <details className="space-y-2" open={apiRows.some((r) => r.available)}>
          <summary className="text-body cursor-pointer font-medium">{ui("CLI 없이 쓰기 · API 키로 연결")}</summary>
          <p className={hintClass}>{ui("터미널을 쓸 수 없으면 공급자 API 키로 채팅할 수 있습니다. 사용량은 공급자 계정에 과금됩니다. 보호 문서 실행에는 쓸 수 없습니다.")}</p>
          {apiRows.map((row) => (
            <div key={row.id} className="text-body flex flex-wrap items-baseline gap-x-3 gap-y-1">
              <strong>{row.label}</strong>
              <ApiKeyConnect runtime={row} className="flex-1" />
            </div>
          ))}
        </details>
      )}
      {browserStep && !rows?.length && <a className="text-body text-link underline" href={browser === "chrome" ? "https://www.google.com/chrome/" : "https://lite.ego.app/"} target="_blank" rel="noreferrer">
        {ui("{0} 공식 안내", [browser === "chrome" ? "Google Chrome" : "ego lite"])}
      </a>}
      <Notice error={complete.error} />
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="outline" disabled={doctor.isFetching} onClick={() => doctor.refetch()}>{ui("다시 점검")}</Button>
        {browserStep && <Button size="sm" variant="ghost" disabled={complete.isPending} onClick={() => changeStep(false)}>{ui("이전")}</Button>}
        {browserStep ? <Button size="sm" disabled={complete.isPending} onClick={() => {
          // Usage statistics stay undecided unless the box is ticked.
          if (shareUsage) analytics.consent.mutate(true);
          if (user.onboarding_completed_at && browser === (user.monitor_browser ?? "ego-lite")) onDone();
          else complete.mutate(browser, { onSuccess: onDone });
        }}>{ui("가이드 마치기")}</Button> : <Button size="sm" onClick={() => changeStep(true)}>
          {ui("브라우저 설정으로")}
        </Button>}
      </div>
    </>
  );
}
