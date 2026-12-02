"use client";

import { MonitorBrowserSelect, type MonitorBrowser } from "./monitor-browser";
import { BrowserProfileSettings } from "./browser-profiles";
import { CliConnect, isCliAccount } from "./cli-connect";
import { UsageStatisticsNote } from "@/components/settings/usage-statistics";
import { useAnalytics } from "@/domain/analytics/use-analytics";
import { apiClient } from "@/lib/api-client";
import { useMutation } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useCompleteDesktopSetup } from "@/domain/desktop/use-complete-desktop-setup";
import { Button } from "@/components/ui/button";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { useAuthStore } from "@/stores";
import { Notice, hintClass, safeLink, useWorkbenchData, type Doctor, type RuntimeInfo } from "./shared";

function browserStatus(row: RuntimeInfo) {
  return row.installed ? "감지됨" : "미감지";
}

export function DesktopSetupGuide({ settings = false }: { settings?: boolean }) {
  const ui = useWorkspaceText();
  const user = useAuthStore((state) => state.user);
  const [desktop, setDesktop] = useState(false);
  const [opened, setOpened] = useState(false);
  const [browserStep, setBrowserStep] = useState(false);
  const title = useRef<HTMLHeadingElement>(null);
  const launcher = useRef<HTMLButtonElement>(null);
  const visible = desktop && !!user && (settings ? opened : !user.onboarding_completed_at);
  const doctor = useWorkbenchData<Doctor>("runtime/doctor", false, visible);
  const [choice, setChoice] = useState<MonitorBrowser>();
  const browser = choice ?? user?.monitor_browser ?? "ego-lite";
  const openChrome = useMutation({ mutationFn: () => apiClient.post("/workbench/runtime/chrome-profile") });
  const complete = useCompleteDesktopSetup();
  const analytics = useAnalytics();
  const [shareUsage, setShareUsage] = useState(false);
  useEffect(() => setDesktop("agentKitDesktop" in window), []);

  function changeStep(browser: boolean) {
    setBrowserStep(browser);
    requestAnimationFrame(() => title.current?.focus());
  }

  function closeGuide() {
    setOpened(false);
    setChoice(undefined);
    openChrome.reset();
    setBrowserStep(false);
    requestAnimationFrame(() => {
      if (settings) launcher.current?.focus();
      else document.getElementById("main")?.focus();
    });
  }

  if (!desktop || !user) return null;
  if (!visible) return settings && (
    <Button ref={launcher} variant="outline" onClick={() => { setOpened(true); changeStep(false); }}>
      {ui("시작 가이드 열기")}
    </Button>
  );

  const rows = doctor.data?.runtimes.filter(r => browserStep ? r.id === browser : isCliAccount(r.id));
  return (
    <section aria-label={ui("시작 가이드")} className="max-h-[50dvh] shrink-0 space-y-3 overflow-y-auto border-b bg-card p-4">
      <h2 ref={title} tabIndex={-1} className="text-heading font-semibold">
        {browserStep ? ui("2/2 · 브라우저 설정") : ui("1/2 · 채팅 실행기 연결")}
      </h2>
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
          if (user.onboarding_completed_at && browser === (user.monitor_browser ?? "ego-lite")) closeGuide();
          else complete.mutate(browser, { onSuccess: closeGuide });
        }}>{ui("가이드 마치기")}</Button> : <Button size="sm" onClick={() => changeStep(true)}>
          {ui("브라우저 설정으로")}
        </Button>}
      </div>
    </section>
  );
}
