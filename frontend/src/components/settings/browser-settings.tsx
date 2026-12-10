"use client";

import { Button } from "@/components/ui/button";
import { BrowserProfileSettings } from "@/components/workbench/browser-profiles";
import { MonitorBrowserSelect } from "@/components/workbench/monitor-browser";
import { EgoLiteInstall } from "@/components/workbench/runner-install";
import {
  Notice, WorkbenchStatus, hintClass, safeLink, sectionClass, useWorkbenchData, type Doctor,
} from "@/components/workbench/shared";
import { useMonitorBrowser } from "@/domain/desktop/use-monitor-browser";
import { useOpenChromeProfile } from "@/domain/runtime/use-chrome-profile";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { useAuthStore } from "@/stores";

/**
 * Settings → Browser: the default browser for page reads and web schedules, ego lite's install
 * state and sign-in profile, and the POOKA-only Chrome work profile.
 */
export function BrowserSettings() {
  const ui = useWorkspaceText();
  const doctor = useWorkbenchData<Doctor>("runtime/doctor");
  const preferred = useAuthStore((state) => state.user?.monitor_browser ?? "ego-lite");
  const choose = useMonitorBrowser();
  const openChrome = useOpenChromeProfile();
  const ego = doctor.data?.runtimes.find((row) => row.id === "ego-lite");
  const chrome = doctor.data?.runtimes.find((row) => row.id === "chrome");
  const chromeGuide = safeLink(chrome?.install_url ?? null);

  return (
    <div className="space-y-4">
      <section className={sectionClass} aria-labelledby="default-browser-title">
        <h3 id="default-browser-title" className="text-body font-semibold">{ui("기본 브라우저")}</h3>
        <p className={hintClass}>{ui("새 웹 예약과 에이전트의 페이지 읽기는 이 브라우저로 시작합니다. 기존 웹 예약은 예약 수정 화면에서 바꿉니다.")}</p>
        <MonitorBrowserSelect value={choose.variables ?? preferred} onChange={(browser) => choose.mutate(browser)} />
        <Notice error={choose.error} />
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="outline" disabled={doctor.isFetching} onClick={() => doctor.refetch()}>
            {ui("다시 점검")}
          </Button>
          {doctor.isFetching && <p role="status" className={hintClass}>{ui("로컬 환경을 확인하고 있습니다…")}</p>}
        </div>
        <Notice error={doctor.error} />
      </section>

      <section className={sectionClass} aria-labelledby="ego-lite-title">
        <h3 id="ego-lite-title" className="text-body font-semibold">ego lite</h3>
        {ego && (
          <div className="text-body flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <span className="font-medium">{ui("설치 상태")}</span>
            <EgoLiteInstall runtime={ego} />
          </div>
        )}
      </section>
      <BrowserProfileSettings />

      <section className={sectionClass} aria-labelledby="chrome-profile-title">
        <h3 id="chrome-profile-title" className="text-body font-semibold">{ui("Chrome 업무 프로필")}</h3>
        {chrome && (
          <div className="flex flex-wrap items-center gap-1">
            <WorkbenchStatus tone={chrome.installed ? "success" : "neutral"}>
              {chrome.installed ? ui("감지됨") : ui("미감지")}
            </WorkbenchStatus>
            {chrome.version && <span className={hintClass}>{chrome.version}</span>}
          </div>
        )}
        <p className={hintClass}>{ui("Chrome은 창 없이 읽고, 로그인이 필요한 페이지를 만나면 그때만 POOKA 전용 Chrome 창을 띄웁니다. 미리 로그인해 두려면 아래에서 창을 여세요. 새 예약과 에이전트 읽기는 이 프로필을 씁니다.")}</p>
        <Button size="sm" variant="outline" disabled={openChrome.isPending || chrome?.installed === false}
          onClick={() => openChrome.mutate()}>{ui("Chrome 업무 프로필 열기")}</Button>
        <Notice error={openChrome.error} />
        {chrome && !chrome.installed && chromeGuide && (
          <a className="text-link text-body underline underline-offset-2" href={chromeGuide} target="_blank" rel="noreferrer">
            {ui("{0} 공식 안내", ["Google Chrome"])}
          </a>
        )}
      </section>
    </div>
  );
}
