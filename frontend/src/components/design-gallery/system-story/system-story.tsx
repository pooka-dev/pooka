"use client";

import { ArrowUp, Eye, Paperclip, Plus, Search, TriangleAlert, X } from "lucide-react";
import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";

import RelativeTime from "@/components/8starlabs-ui/relative-time";
import {
  Banner,
  BannerAction,
  BannerClose,
  BannerIcon,
  BannerTitle,
} from "@/components/kibo-ui/banner";
import {
  MiniCalendar,
  MiniCalendarDay,
  MiniCalendarDays,
  MiniCalendarNavigation,
} from "@/components/kibo-ui/mini-calendar";
import {
  Snippet,
  SnippetCopyButton,
  SnippetHeader,
  SnippetTabsContent,
  SnippetTabsList,
  SnippetTabsTrigger,
} from "@/components/kibo-ui/snippet";
import { Status, StatusIndicator, StatusLabel } from "@/components/kibo-ui/status";
import { DayTimeline } from "@/components/schedule/day-timeline";
import { Button, IconButton, Input, Label } from "@/components/ui";
import { toDayTimeline } from "@/lib/schedule/adapters";
import { cn } from "@/lib/utils";

import {
  ruleNames,
  SAMPLE_NOW,
  SAMPLE_TODAY,
  SAMPLE_WEEK_START,
  SAMPLE_ZONE,
  sampleOccurrences,
} from "../schedule-stories/fixtures";
import { type AuditResult, runAudit } from "./audit";

const copy = {
  ko: {
    intro:
      "부품을 높이 단계별로 놓고, 실제 화면의 조합을 그대로 모았습니다. 아래 측정은 같은 줄 조작의 외곽 높이, 가운데 축과 가로 넘침을 페이지에서 바로 확인합니다.",
    steps: "높이 단계",
    combos: "실제 조합",
    parts: "부품",
    result: "측정 결과",
    pass: (n: number) => `조작 ${n}개 · 어긋남 없음`,
    fail: (n: number, issues: number) => `조작 ${n}개 · 어긋남 ${issues}건`,
    measuring: "측정 중",
  },
  en: {
    intro:
      "Parts are grouped by height step and real product combinations are reproduced. The audit below checks outer heights, shared centers and overflow on this page.",
    steps: "Height steps",
    combos: "Product combinations",
    parts: "Parts",
    result: "Audit",
    pass: (n: number) => `${n} controls · no issues`,
    fail: (n: number, issues: number) =>
      `${n} controls · ${issues} issue${issues === 1 ? "" : "s"}`,
    measuring: "Measuring",
  },
} as const;

function Combo({
  name,
  note,
  children,
  className,
}: {
  name: string;
  note: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <figure className="m-0 min-w-0 space-y-2">
      <figcaption className="flex flex-wrap items-baseline gap-x-2">
        <span className="ds-control-text font-medium">{name}</span>
        <span className="ds-meta">{note}</span>
      </figcaption>
      <div className={cn("ds-surface min-w-0", className)}>{children}</div>
    </figure>
  );
}

function Step({ px, label, children }: { px: number; label: string; children: ReactNode }) {
  return (
    <div className="grid min-w-0 grid-cols-1 items-center gap-2 border-b py-2 last:border-b-0 @md:grid-cols-[5rem_minmax(0,1fr)] @md:gap-3">
      <span className="ds-meta">
        <span className="ds-code text-foreground">{px}px</span> · {label}
      </span>
      <div data-audit-row={`${px}px 단계`} className="flex min-w-0 flex-wrap items-center gap-2">
        {children}
      </div>
    </div>
  );
}

export function SystemStory({ locale }: { locale: "ko" | "en" }) {
  const t = copy[locale];
  const root = useRef<HTMLDivElement>(null);
  const [result, setResult] = useState<AuditResult | null>(null);

  const measure = useCallback(() => {
    if (root.current) setResult(runAudit(root.current));
  }, []);

  useEffect(() => {
    let frame = requestAnimationFrame(measure);
    void document.fonts?.ready.then(() => {
      frame = requestAnimationFrame(measure);
    });
    const observer = new ResizeObserver(() => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(measure);
    });
    if (root.current) observer.observe(root.current);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
    };
  }, [measure]);

  const rows = toDayTimeline(sampleOccurrences, SAMPLE_TODAY, ruleNames).slice(0, 3);

  return (
    <div ref={root} className="space-y-6" data-system-audit>
      <p className="ds-body max-w-prose">{t.intro}</p>

      <section aria-labelledby="system-result" className="ds-surface space-y-2" data-audit-summary>
        <h3 id="system-result" className="ds-heading">
          {t.result}
        </h3>
        <p role="status" className="ds-body flex flex-wrap items-center gap-2">
          {result === null ? (
            t.measuring
          ) : (
            <Status tone={result.issues.length ? "danger" : "success"}>
              <StatusIndicator />
              <StatusLabel>
                {result.issues.length
                  ? t.fail(result.checked, result.issues.length)
                  : t.pass(result.checked)}
              </StatusLabel>
            </Status>
          )}
        </p>
        {result?.issues.length ? (
          <ul className="ds-body list-disc space-y-1 pl-5" data-audit-issues>
            {result.issues.map((issue, index) => (
              <li key={index}>
                <span className="font-medium">{issue.name}</span> · {issue.detail}
              </li>
            ))}
          </ul>
        ) : null}
      </section>

      <section aria-labelledby="system-steps" className="space-y-2">
        <h3 id="system-steps" className="ds-heading">
          {t.steps}
        </h3>
        <div className="ds-surface py-1">
          <Step px={28} label="보조 조작">
            <IconButton aria-label="첨부" data-expect="28">
              <Paperclip aria-hidden />
            </IconButton>
            <Button type="button" variant="outline" size="compact" data-expect="28">
              열기
            </Button>
            <SnippetCopyButton value="codex login" data-expect="28" />
            <fieldset className="ds-segment" data-expect="32" data-audit-free>
              <legend className="sr-only">보기</legend>
              <Button
                type="button"
                variant="ghost"
                aria-pressed
                className="ds-segment-item"
                data-expect="28"
              >
                목록
              </Button>
              <Button
                type="button"
                variant="ghost"
                aria-pressed={false}
                className="ds-segment-item"
                data-expect="28"
              >
                하루
              </Button>
            </fieldset>
          </Step>
          <Step px={32} label="일반 조작">
            <Button type="button" data-expect="32">
              저장
            </Button>
            <Button
              type="button"
              variant="outline"

              data-expect="32"
            >
              보낼 내용 보기
            </Button>
            <Input
              aria-label="예약 이름"
              placeholder="예약 이름"
              className="min-w-0 flex-1 basis-40"
              data-expect="32"
            />
            <select
              aria-label="반복"
              className="ds-control ds-control-text ds-control-box bg-card rounded-md border px-2"
              data-expect="32"
            >
              <option>매일</option>
            </select>
          </Step>
          <Step px={36} label="결정 조작">
            <Button type="button" size="decision" data-expect="36">
              이번만 전송
            </Button>
            <Button type="button" size="decision" data-expect="36">
              이 버전 확정
            </Button>
            <Button type="button" variant="destructive" size="decision" data-expect="36">
              샘플 삭제
            </Button>
            <Button type="button" variant="outline" size="decision" data-expect="36">
              취소
            </Button>
          </Step>
          <Step px={40} label="작업줄">
            <div
              className="bg-background flex h-10 items-center gap-0.5 rounded-md border px-1"
              data-expect="40"
              data-audit-name="작업줄 영역"
            >
              <IconButton aria-label="탐색 접기" data-expect="28" data-audit-free>
                <Eye aria-hidden />
              </IconButton>
            </div>
          </Step>
        </div>
      </section>

      <section aria-labelledby="system-combos" className="space-y-4">
        <h3 id="system-combos" className="ds-heading">
          {t.combos}
        </h3>

        <div className="grid gap-4 @2xl:grid-cols-2">
          <Combo name="작업줄" note="40px 안에 28 · 32 조작">
            <div
              data-audit-row="작업줄"
              className="bg-background -m-3 flex min-h-10 flex-wrap items-center gap-0.5 rounded-t-lg border-b px-1"
            >
              <IconButton aria-label="탐색 접기" data-expect="28">
                <Eye aria-hidden />
              </IconButton>
              <Button type="button" variant="ghost" data-expect="32">
                대화
              </Button>
              <Button type="button" variant="secondary" className="gap-1.5" data-expect="32">
                예약 작업
                <span className="bg-primary text-primary-foreground inline-grid h-4 min-w-4 place-items-center rounded-[4px] px-1 text-xs leading-none">
                  3
                </span>
              </Button>
            </div>
          </Combo>

          <Combo name="목록 도구줄" note="거르기 트랙 · 검색 · 새 예약 모두 32">
            <div data-audit-row="목록 도구줄" className="flex flex-wrap items-center gap-2">
              <fieldset className="ds-segment" data-expect="32">
                <legend className="sr-only">상태로 거르기</legend>
                <Button type="button" variant="ghost" aria-pressed className="ds-segment-item">
                  전체 9
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  aria-pressed={false}
                  className="ds-segment-item"
                >
                  확인 필요 4
                </Button>
              </fieldset>
              <label
                className="ds-control bg-card flex min-h-8 min-w-0 flex-1 items-center gap-2 rounded-md border px-2"
                data-expect="32"
              >
                <Search aria-hidden className="text-muted-foreground size-4 shrink-0" />
                <span className="sr-only">작업 이름으로 찾기</span>
                <input
                  className="min-w-0 flex-1 bg-transparent outline-none"
                  placeholder="작업 이름으로 찾기"
                />
              </label>
              <Button type="button" variant="outline" className="pl-2.5" data-expect="32">
                <Plus aria-hidden />새 예약
              </Button>
            </div>
          </Combo>

          <Combo name="예약 목록 행" note="36px 행 · 칩 20 · 열기 28, 결정은 패널에서">
            <div className="overflow-x-auto">
              <table className="ds-body w-full border-collapse">
                <tbody>
                  <tr data-audit-row="예약 목록 행" data-expect="36" className="h-9">
                    <td className="align-middle">
                      <Status tone="warning" size="compact" data-expect="20">
                        <StatusIndicator />
                        <StatusLabel>로그인 대기</StatusLabel>
                      </Status>
                    </td>
                    <td className="px-2 align-middle font-medium">신규 입찰 공고 수집</td>
                    <td className="text-muted-foreground px-2 align-middle">
                      <RelativeTime
                        date="2026-11-26T09:03:00+09:00"
                        now={SAMPLE_NOW}
                        timeZone={SAMPLE_ZONE}
                      />
                    </td>
                    <td className="text-right align-middle">
                      <Button type="button" variant="outline" size="compact" data-expect="28">
                        열기
                      </Button>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </Combo>

          <Combo name="패널 머리" note="제목 · 칩 24 · 닫기 28">
            <div data-audit-row="패널 머리" className="flex flex-wrap items-center gap-2">
              <h4 className="ds-heading min-w-0 flex-1 truncate">견적 변경 확인</h4>
              <Status tone="warning" data-expect="24">
                <StatusIndicator />
                <StatusLabel>읽기 범위 확인 필요</StatusLabel>
              </Status>
              <IconButton aria-label="패널 닫기" data-expect="28">
                <X aria-hidden />
              </IconButton>
            </div>
          </Combo>

          <Combo name="배너와 행동" note="행동 32 · 닫기 28" className="p-0">
            <div data-audit-row="배너">
              <Banner tone="warning" inset>
                <BannerIcon icon={TriangleAlert} tone="warning" />
                <BannerTitle>외부 요약 전송 동의가 없어 멈춘 회차가 있어요.</BannerTitle>
                <BannerAction data-expect="32">전송 범위 확인</BannerAction>
                <BannerClose data-expect="28" />
              </Banner>
            </div>
          </Combo>

          <Combo name="명령 복사" note="탭 트랙 32 · 탭 28 · 복사 28" className="p-0">
            <Snippet defaultValue="login">
              <div data-audit-row="명령 복사 머리">
                <SnippetHeader>
                  <SnippetTabsList data-expect="32" data-audit-free>
                    <SnippetTabsTrigger value="login" data-expect="28">
                      로그인
                    </SnippetTabsTrigger>
                    <SnippetTabsTrigger value="check" data-expect="28">
                      버전 확인
                    </SnippetTabsTrigger>
                  </SnippetTabsList>
                  <SnippetCopyButton value="codex login" data-expect="28" />
                </SnippetHeader>
              </div>
              <SnippetTabsContent value="login">codex login</SnippetTabsContent>
              <SnippetTabsContent value="check">codex --version</SnippetTabsContent>
            </Snippet>
          </Combo>

          <Combo name="확인창 바닥" note="취소 · 삭제 36, 삭제는 위험 색">
            <div data-audit-row="확인창 바닥" className="flex flex-wrap justify-end gap-2">
              <Button type="button" variant="outline" size="decision" data-expect="36">
                취소
              </Button>
              <Button type="button" variant="destructive" size="decision" data-expect="36">
                샘플 삭제
              </Button>
            </div>
          </Combo>

          <Combo name="결정 쌍" note="재개 · 로그인 36">
            <div data-audit-row="결정 쌍" className="flex flex-wrap gap-2">
              <Button type="button" size="decision" data-expect="36">
                로그인 완료 · 같은 회차 재개
              </Button>
              <Button type="button" variant="outline" size="decision" data-expect="36">
                브라우저에서 로그인
              </Button>
            </div>
          </Combo>

          <Combo name="폼 줄" note="입력 · 선택 · 저장 32">
            <div data-audit-row="폼 줄" className="flex flex-wrap items-center gap-2">
              <Label htmlFor="system-name" className="ds-control-text">
                예약 이름
              </Label>
              <Input id="system-name" className="min-w-0 flex-1 basis-40" data-expect="32" />
              <select
                aria-label="반복 주기"
                className="ds-control ds-control-text ds-control-box bg-card rounded-md border px-2"
                data-expect="32"
              >
                <option>매주</option>
              </select>
              <Button type="button" data-expect="32">
                저장
              </Button>
            </div>
          </Combo>

          <Combo name="날짜 선택" note="이동 28 · 날짜 묶음">
            <div data-audit-row="날짜 선택" className="overflow-x-auto">
              <MiniCalendar
                aria-label="날짜"
                defaultStartDate={SAMPLE_WEEK_START}
                today={SAMPLE_NOW}
                defaultValue={SAMPLE_NOW}
              >
                <MiniCalendarNavigation direction="prev" data-expect="28" />
                <MiniCalendarDays>
                  {(date) => <MiniCalendarDay key={date.toISOString()} date={date} />}
                </MiniCalendarDays>
                <MiniCalendarNavigation direction="next" data-expect="28" />
              </MiniCalendar>
            </div>
          </Combo>
        </div>

        <Combo
          name="입력창 행동 줄"
          note="첨부 28 · 변경 28 · 보낼 내용 보기 32 · 이번만 전송 36"
          className="rounded-[12px] border-[var(--color-input)] p-1.5"
        >
          <p className="ds-body px-2 py-1">
            변경된 납품일을 거래처 담당자에게 알릴 안내문 초안 써 줘.
          </p>
          <div data-audit-row="입력창 행동 줄" className="flex flex-wrap items-center gap-1">
            <IconButton aria-label="파일 첨부" data-expect="28">
              <Paperclip aria-hidden />
            </IconButton>
            <span className="ds-body text-muted-foreground min-w-0 flex-1 truncate px-1">
              Codex → OpenAI · 이번 입력만 · 2건 가림
            </span>
            <Button
              type="button"
              variant="ghost"
              size="compact"
              className="underline underline-offset-4"
              data-expect="28"
            >
              변경
            </Button>
            <Button
              type="button"
              variant="outline"

              data-expect="32"
            >
              보낼 내용 보기
            </Button>
            <Button type="button" size="decision" className="gap-1" data-expect="36">
              이번만 전송
              <ArrowUp aria-hidden />
            </Button>
          </div>
        </Combo>
      </section>

      <section aria-labelledby="system-parts" className="space-y-2">
        <h3 id="system-parts" className="ds-heading">
          {t.parts}
        </h3>
        <DayTimeline rows={rows} label="11월 26일 예약 회차 일부" startHour={7} endHour={13} />
      </section>
    </div>
  );
}
