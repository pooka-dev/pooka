"use client";

import { useId } from "react";
import { useAnalytics, usePageViews } from "@/domain/analytics/use-analytics";
import { Notice, hintClass, sectionClass } from "@/components/workbench/shared";
import { useWorkspaceText } from "@/lib/workspace-copy";

/** What the opt-in sends, shown wherever the choice is made. */
export function UsageStatisticsNote() {
  const ui = useWorkspaceText();
  return (
    <>
      <p className={hintClass}>
        {ui("켜면 앱 열기, 화면 종류, 실행기 연결과 첨부·페이지 읽기·문서 확정·예약 만들기 횟수만 Google Analytics로 보냅니다. 메시지, 파일 이름, 주소, 방 제목과 계정 정보는 보내지 않습니다.")}
      </p>
      <p className={hintClass}>
        {ui("전송받는 Google(미국)은 접속 IP를 볼 수 있습니다. 끄면 이후 전송을 멈추고 이 기기의 통계 ID를 지우지만, 이미 보낸 데이터는 Google 정책에 따라 보관됩니다.")}
      </p>
    </>
  );
}

/** Settings → Runtime: the device-wide usage-statistics switch. Hidden in builds without IDs. */
export function UsageStatisticsSettings() {
  const ui = useWorkspaceText();
  const id = useId();
  const { status, consent, error } = useAnalytics();
  if (!status?.available) return null;
  return (
    <section className={sectionClass} aria-labelledby={id}>
      <h3 id={id} className="text-heading font-semibold">{ui("사용 통계")}</h3>
      <label className="text-body flex items-start gap-2">
        <input type="checkbox" className="accent-primary mt-1 size-4 shrink-0"
          checked={status.consent === "granted"} disabled={consent.isPending}
          onChange={(event) => consent.mutate(event.currentTarget.checked)} />
        {ui("사용 통계 보내기(선택)")}
      </label>
      <UsageStatisticsNote />
      <Notice error={error} />
    </section>
  );
}

/** Mounted once in the app frame; sends nothing unless this device opted in. */
export function UsagePageViews() {
  usePageViews();
  return null;
}
