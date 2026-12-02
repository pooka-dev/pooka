"use client";

import { useRef, useState } from "react";
import type { ImportableProfile } from "@/api/browser-profiles";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { useBrowserProfiles } from "@/domain/runtime/use-browser-profiles";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { Notice, fieldClass, hintClass, sectionClass, selectClass } from "./shared";

const importLabel = (row: ImportableProfile) =>
  `${row.browser_name} · ${row.name}${row.email ? ` (${row.email})` : ""}`;

/**
 * Picks the ego lite profile whose sign-ins page reads and web schedules use, and brings a
 * profile from Chrome or another browser into ego lite with ego lite's own import.
 */
export function BrowserProfileSettings() {
  const ui = useWorkspaceText();
  const { query, choose, importProfile } = useBrowserProfiles();
  const [importing, setImporting] = useState<ImportableProfile | null>(null);
  const opener = useRef<HTMLButtonElement | null>(null);
  const data = query.data;
  const fallback = data?.profiles.find((profile) => profile.default) ?? data?.profiles[0];
  const missing = data?.chosen && !data.profiles.some((profile) => profile.id === data.chosen);

  return (
    <section className={sectionClass} aria-labelledby="browser-profile-title">
      <h3 id="browser-profile-title" className="text-heading font-semibold">{ui("브라우저 로그인 세션")}</h3>
      <p className={hintClass}>
        {ui("에이전트의 페이지 읽기와 웹 예약은 고른 ego lite 프로필의 로그인 상태를 그대로 씁니다. 로그인이 필요한 페이지는 읽는 도중 그 창에서 로그인하면 이어서 읽습니다.")}
      </p>
      {query.isPending && <p role="status" className={hintClass}>{ui("ego lite 프로필을 확인하고 있습니다…")}</p>}
      <Notice error={query.error ?? choose.error} />
      {data && !data.available && (
        <p className={hintClass}>{ui("ego lite가 설치되어 있지 않습니다. Chrome을 고르면 POOKA 전용 Chrome 업무 프로필에서 한 번 로그인해 씁니다.")}</p>
      )}
      {data?.available && (
        <label className={fieldClass}>
          {ui("ego lite 프로필")}
          <select className={selectClass} value={data.chosen ?? ""} disabled={choose.isPending}
            aria-invalid={missing ? true : undefined}
            onChange={(event) => choose.mutate(event.target.value || null)}>
            {missing && data.chosen && (
              <option value={data.chosen} disabled>{ui("ego lite에 없는 프로필 ({0})", [data.chosen])}</option>
            )}
            <option value="">
              {fallback ? ui("ego lite 기본 프로필 ({0})", [fallback.name]) : ui("ego lite 기본 프로필")}
            </option>
            {data.profiles.map((profile) => (
              <option key={profile.id} value={profile.id}>
                {profile.default ? ui("{0} (기본)", [profile.name]) : profile.name}
              </option>
            ))}
          </select>
        </label>
      )}
      {missing && (
        <p role="alert" className="text-status-danger text-meta">
          {ui("고른 프로필이 ego lite에 없습니다. 읽기 전에 프로필을 다시 고르세요.")}
        </p>
      )}
      {data?.available && data.importable.length > 0 && (
        <div className="space-y-1">
          <p className="text-body font-medium">{ui("다른 브라우저의 로그인 가져오기")}</p>
          <p className={hintClass}>
            {ui("Chrome 등에서 쓰던 프로필을 ego lite로 가져오면 그 로그인 상태로 바로 읽습니다. 가져온 프로필을 읽기에 씁니다.")}
          </p>
          <ul className="space-y-1">
            {data.importable.map((row) => (
              <li key={`${row.browser}/${row.profile}`} className="text-body flex min-w-0 flex-wrap items-center gap-2">
                <span className="min-w-0 wrap-anywhere">{importLabel(row)}</span>
                <Button type="button" size="compact" variant="outline" disabled={importProfile.isPending}
                  onClick={(event) => { opener.current = event.currentTarget; importProfile.reset(); setImporting(row); }}>
                  {ui("ego lite로 가져오기")}
                </Button>
              </li>
            ))}
          </ul>
        </div>
      )}
      <ConfirmDialog
        open={importing !== null}
        onOpenChange={(open) => { if (!importProfile.isPending && !open) setImporting(null); }}
        title={ui("{0} 프로필을 ego lite로 가져올까요?", [importing ? importLabel(importing) : ""])}
        description={ui("ego lite가 이 프로필의 로그인 상태(쿠키) 등 브라우저 데이터를 새 ego lite 프로필로 복사합니다. 기존 ego lite 프로필은 그대로 두고, 가져온 프로필을 페이지 읽기와 웹 예약에 씁니다. 원래 브라우저를 닫아 두면 더 안정적으로 가져옵니다.")}
        cancelLabel={ui("취소")}
        confirmLabel={importProfile.isPending ? ui("가져오는 중…") : ui("가져오기")}
        loading={importProfile.isPending}
        returnFocus={opener.current}
        onConfirm={() => {
          if (!importing) return;
          importProfile.mutate(
            { browser: importing.browser, profile: importing.profile },
            { onSuccess: () => setImporting(null) },
          );
        }}
      >
        <Notice error={importProfile.error} />
      </ConfirmDialog>
    </section>
  );
}
