import { Code2, ListChecks } from "lucide-react";

import { buttonVariants } from "@/components/ui/button";

const copy = {
  ko: {
    layout: "배치와 포커스",
    layoutRule: "보조 작업은 채팅 옆 그리드에 두고 좁은 화면에서는 아래 행에 둡니다. 넓은 화면에서 대화 목록·미리보기·작업 파일의 경계는 키보드나 드래그로 조절합니다. 화면 표시 설정은 상단 ⋯에 둡니다.",
    areas: ["채팅", "보조 작업"],
    navigation: "대화 목록과 확인 필요",
    attention: "확인 필요",
    room: "거래처 공지 검토",
    pending: "셀 3개 변경안 대기",
    time: "5분 전",
    navigationRule: "대기 건수는 방 목록 응답에서 읽습니다. 두 줄 방 행에는 실행기, 제목, 상태 문구와 상대 시각을 표시합니다.",
    composer: "새 대화와 작성란",
    composerRule: "작성란을 가운데에 두고 실행기 상태와 문서 작업·예약·최근 확정본 바로가기를 가까이 배치합니다. 모델 선택에는 실행기·모델·노력 수준을 표시하고 Default, 검색, 설명, 노력 수준 세그먼트를 제공합니다.",
    protection: "탐지한 개인정보를 기기에서 가명처리",
    queue: "대기 중",
    queueRule: "실행 중에는 대기 목록을 작성란 위에 둡니다.",
    sendNow: "지금 보내기",
    draft: "에이전트에게 보낼 메시지",
    runner: "Codex · Default · 보통",
    shortcuts: ["문서 작업", "예약", "최근 확정본"],
    documents: "문서 작업",
    steps: ["기준 문서", "근거", "보호 사본", "변경안", "확정"],
    documentRule: "단계는 우측 패널 상단에 고정합니다. 한 단계에 주 행동 하나를 강조하며, 파일·셀 선택을 이어서 사용합니다. 발신과 확정은 각각 사용자 확인을 거칩니다.",
    schedules: "놓친 예약의 행동 크기",
    single: ["지금 한 번 실행", "건너뛰기", "채팅방 열기"],
    batch: ["모두 순차 실행", "모두 동시 실행"],
    scheduleRule: "개별 조작은 28px, 목록 아래 일괄 실행은 36px입니다. UI 크기 100% 기준입니다.",
    appearance: "색, 글자와 AI 결과",
    appearanceRule: "기본 다크는 중립 팔레트입니다. 앱 전체가 단일 앱 글꼴(기본 Pretendard)과 단일 기준 글자 크기(기본 12px)에서 계산된 4단계 역할을 따릅니다. 일반 도구 호출은 접을 수 있는 한 줄에 묶습니다.",
    assistant: "AI가 만든 화면",
    assistantExample: "에이전트가 생성한 결과를 이 영역에 표시합니다.",
  },
  en: {
    layout: "Layout and focus",
    layoutRule: "Open supporting work beside chat and stack it below at narrow widths. On wide screens resize the room list, preview, and files with the keyboard or by dragging their dividers. Place Appearance settings in the top ⋯ menu.",
    areas: ["Chat", "Supporting work"],
    navigation: "Room list and attention",
    attention: "Needs attention",
    room: "Review supplier notice",
    pending: "3 cell changes to review",
    time: "5 min ago",
    navigationRule: "Read the pending count from the room list. Use two lines for the runner, title, status text, and relative time.",
    composer: "New chat and composer",
    composerRule: "Center the composer near the runner status and shortcuts for document work, schedules, and the latest approved workbook. Show runner, model, and effort. Offer Default, search, descriptions, and effort segments.",
    protection: "Detected personal data is masked on this device",
    queue: "Queued",
    queueRule: "During a run, place the queue above the composer.",
    sendNow: "Send now",
    draft: "Message to the agent",
    runner: "Codex · Default · Medium",
    shortcuts: ["Document work", "Schedules", "Latest approved workbook"],
    documents: "Document work",
    steps: ["Base workbook", "Evidence", "Protected copy", "Changes", "Approval"],
    documentRule: "Keep the steps visible at the top of the right pane. Highlight one primary action per step and retain file and cell selections. Sending and approval each require user confirmation.",
    schedules: "Missed schedule actions",
    single: ["Run once now", "Skip", "Open conversation"],
    batch: ["Run all in order", "Run all concurrently"],
    scheduleRule: "Use 28px controls within a card and 36px controls for batch actions below the list, at 100% interface size.",
    appearance: "Color, type, and assistant output",
    appearanceRule: "Use the neutral default dark palette. The entire app follows one app font (Pretendard by default) and a four-step type scale anchored on a single base size (12px default). Group consecutive routine tool calls in a collapsible line.",
    assistant: "Built by the assistant",
    assistantExample: "This area contains assistant-generated output.",
  },
} as const;

export function WorkspaceStory({ locale }: { locale: keyof typeof copy }) {
  const t = copy[locale];
  return (
    <div className="grid gap-3">
      <section className="ds-surface space-y-2">
        <h3 className="text-heading">{t.layout}</h3>
        <p className="ds-body">{t.layoutRule}</p>
        <div className="ds-workspace-layout text-meta grid gap-px overflow-hidden rounded-md border">
          {t.areas.map((label) => <p key={label} className="bg-card px-3 py-2">{label}</p>)}
        </div>
      </section>
      <section className="ds-surface space-y-2">
        <h3 className="text-heading">{t.navigation}</h3>
        <p className="ds-body">{t.navigationRule}</p>
        <div className="bg-background max-w-80 space-y-2 rounded-md border p-2">
          <p className="text-body flex items-center gap-2">
            <ListChecks className="size-4" aria-hidden="true" />
            {t.attention}
            <span className="bg-status-warning/15 text-status-warning ml-auto rounded-full px-1.5 text-meta">2</span>
          </p>
          <div className="bg-accent grid grid-cols-[auto_minmax(0,1fr)] items-start gap-x-2 rounded px-2 py-1">
            <Code2 aria-label="Codex" role="img" className="text-muted-foreground row-span-2 mt-0.5 size-3.5" />
            <p className="text-body flex min-w-0 items-center gap-1.5">
              <span className="min-w-0 wrap-anywhere">{t.room}</span>
              <span className="bg-status-warning size-1.5 shrink-0 rounded-full" aria-hidden="true" />
            </p>
            <p className="text-meta flex flex-wrap justify-between gap-x-2">
              <span className="text-status-warning">{t.pending}</span><span className="text-muted-foreground">{t.time}</span>
            </p>
          </div>
        </div>
      </section>
      <section className="ds-surface space-y-2">
        <h3 className="text-heading">{t.composer}</h3>
        <p className="ds-body">{t.composerRule}</p>
        <div className="bg-background max-w-md space-y-2 rounded-md border p-2">
          <div className="bg-card space-y-2 rounded-md border p-2">
            <p className="text-meta text-muted-foreground">{t.draft}</p>
            <p className="text-meta flex flex-wrap items-center gap-x-2 gap-y-1">
              <span>{t.runner}</span>
              <span className="text-status-success">{t.protection}</span>
            </p>
          </div>
          <ul className="text-meta flex flex-wrap gap-1">
            {t.shortcuts.map((label) => <li className="rounded-md border px-2 py-1" key={label}>{label}</li>)}
          </ul>
        </div>
        <p className="ds-body">{t.queueRule}</p>
        <p className="text-meta flex max-w-md flex-wrap justify-between gap-1 rounded-md border p-2">
          <span>{t.queue}</span><span className="text-muted-foreground">{t.sendNow}</span>
        </p>
      </section>
      <section className="ds-surface space-y-2">
        <h3 className="text-heading">{t.documents}</h3>
        <p className="ds-body">{t.documentRule}</p>
        <ol className="text-meta flex flex-wrap gap-1">
          {t.steps.map((step, index) => (
            <li key={step} aria-current={index === 3 ? "step" : undefined}
              className="rounded-md px-2 py-1 aria-[current=step]:bg-secondary aria-[current=step]:font-semibold">{step}</li>
          ))}
        </ol>
      </section>
      <section className="ds-surface space-y-2">
        <h3 className="text-heading">{t.schedules}</h3>
        <p className="ds-body">{t.scheduleRule}</p>
        <div className="flex flex-wrap gap-1">
          {t.single.map((label, index) => (
            <span key={label} className={buttonVariants({ size: "compact", variant: index ? "ghost" : "secondary" })}>{label}</span>
          ))}
        </div>
        <div className="flex flex-wrap gap-2 border-t pt-2">
          {t.batch.map((label, index) => (
            <span key={label} className={buttonVariants({ size: "decision", variant: index ? "outline" : "default" })}>{label}</span>
          ))}
        </div>
      </section>
      <section className="ds-surface space-y-2">
        <h3 className="text-heading">{t.appearance}</h3>
        <p className="ds-body">{t.appearanceRule}</p>
        <div className="bg-background rounded-lg border border-dashed p-2">
          <p className="text-meta text-muted-foreground">{t.assistant}</p>
          <p className="text-body">{t.assistantExample}</p>
        </div>
      </section>
    </div>
  );
}
