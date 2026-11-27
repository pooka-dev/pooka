/**
 * Synthetic schedule data in the shape of lib/schedule/contract (current fields plus the
 * proposed G2–G5 fields). Times are Asia/Seoul; "now" is fixed so samples stay stable.
 */
import type {
  OccurrenceStatus,
  RunDetail,
  RunView,
  ScheduleOccurrence,
} from "@/lib/schedule/contract";

export const SAMPLE_ZONE = "Asia/Seoul";
export const SAMPLE_TODAY = "2026-11-26";
export const SAMPLE_NOW = new Date("2026-11-26T10:12:00+09:00");
export const SAMPLE_WEEK_START = new Date("2026-11-24T12:00:00+09:00");

const DAYS = ["2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27", "2026-11-28"] as const;

type Rule = { id: string; name: string; room: string; clock: string; weekday?: number };

export const sampleRules: Rule[] = [
  { id: "deadline", name: "마감 일정 비교", room: "주간 업무 정리", clock: "08:30" },
  { id: "bids", name: "신규 입찰 공고 수집", room: "입찰 공고 확인", clock: "09:00" },
  { id: "prices", name: "주간 가격표 요약", room: "주간 업무 정리", clock: "09:30", weekday: 3 },
  { id: "market", name: "시장 동향 요약", room: "주간 업무 정리", clock: "07:00" },
  { id: "quotes", name: "견적 변경 확인", room: "견적 정리", clock: "15:00" },
  { id: "notices", name: "공급사 공지 확인", room: "공급사 공지", clock: "17:00" },
  { id: "rates", name: "거래처 단가표 확인", room: "거래처 단가표", clock: "18:00" },
];

export const ruleNames = Object.fromEntries(sampleRules.map((rule) => [rule.id, rule.name]));

/** Day-specific results; anything else in the past changed or had no change, future is planned. */
const OVERRIDES: Record<string, OccurrenceStatus> = {
  "bids:2026-11-26": "WAITING_AUTH",
  "prices:2026-11-26": "SUMMARIZING",
  "market:2026-11-26": "EXTERNAL_CONSENT_REQUIRED",
  "quotes:2026-11-25": "SCOPE_MISMATCH",
  "notices:2026-11-24": "SKIPPED_MISSED",
  "notices:2026-11-25": "SKIPPED_MISSED",
  "deadline:2026-11-26": "SKIPPED_NO_CHANGE",
};

function iso(day: string, clock: string, addSeconds = 0) {
  const date = new Date(`${day}T${clock}:00+09:00`);
  return new Date(date.getTime() + addSeconds * 1000).toISOString();
}

function statusFor(rule: Rule, day: string, plannedAt: string): OccurrenceStatus {
  const override = OVERRIDES[`${rule.id}:${day}`];
  if (override) return override;
  if (new Date(plannedAt) > SAMPLE_NOW) return "PLANNED";
  return (rule.id.length + Number(day.slice(-2))) % 3 === 0 ? "CHANGED" : "SKIPPED_NO_CHANGE";
}

export const sampleOccurrences: ScheduleOccurrence[] = DAYS.flatMap((day) =>
  sampleRules
    .filter(
      (rule) =>
        rule.weekday === undefined ||
        new Date(`${day}T12:00:00+09:00`).getDay() === rule.weekday + 1,
    )
    .map((rule) => {
      const plannedAt = iso(day, rule.clock);
      const status = statusFor(rule, day, plannedAt);
      const ran = status !== "PLANNED";
      const finished = ran && status !== "SUMMARIZING" && status !== "WAITING_AUTH";
      return {
        rule_id: rule.id,
        room: { id: rule.room, title: rule.room },
        occurrence: status === "SKIPPED_MISSED" ? `missed:${plannedAt}` : plannedAt,
        planned_at: plannedAt,
        timezone: SAMPLE_ZONE,
        run_id: ran ? `${rule.id}-${day}` : null,
        status,
        started_at: ran && status !== "SKIPPED_MISSED" ? iso(day, rule.clock, 4) : null,
        finished_at:
          finished && status !== "SKIPPED_MISSED"
            ? iso(day, rule.clock, rule.id === "prices" ? 78 * 60 : 1500)
            : null,
      };
    }),
);

/** 40 past runs per rule, newest first, with a few that needed attention. */
export function sampleHistory(ruleId: string): RunView[] {
  return Array.from({ length: 40 }, (_, index) => {
    const created = new Date(SAMPLE_NOW.getTime() - (index + 1) * 86_400_000);
    const status =
      index === 0 && ruleId === "quotes"
        ? "SCOPE_MISMATCH"
        : index % 13 === 4
          ? "WAITING_AUTH"
          : index % 17 === 9
            ? "BROWSER_ERROR"
            : index % 3 === 0
              ? "CHANGED"
              : "SKIPPED_NO_CHANGE";
    return {
      id: `${ruleId}-h${index}`,
      status,
      created_at: created.toISOString(),
      summary: status === "CHANGED" ? "변경 3행" : "",
      source_url: "https://portal.example.com",
      source_file_id: null,
    };
  });
}

const step = (
  key: RunDetail["steps"][number]["key"],
  status: RunDetail["steps"][number]["status"],
  start: number,
  seconds: number | null,
  extra: Partial<RunDetail["steps"][number]> = {},
): RunDetail["steps"][number] => ({
  key,
  status,
  started_at: status === "pending" ? null : iso("2026-11-26", "09:30", start),
  finished_at: seconds === null ? null : iso("2026-11-26", "09:30", start + seconds),
  location: "device",
  outputs: [],
  model_calls: 0,
  ...extra,
});

export const sampleDetails: Record<string, RunDetail> = {
  "prices-2026-11-26": {
    id: "prices-2026-11-26",
    status: "SUMMARIZING",
    created_at: iso("2026-11-26", "09:30"),
    summary: "",
    source_url: "https://portal.example.com/prices",
    source_file_id: null,
    steps: [
      step("open", "done", 4, 2, {
        outputs: [{ kind: "screenshot", file_id: "s1", label: "스크린샷 1장 · 가림 적용" }],
      }),
      step("read", "done", 6, 37, {
        outputs: [{ kind: "table", file_id: "t1", label: "표 42행 × 4열" }],
      }),
      step("compare", "done", 43, 1, {
        outputs: [{ kind: "diff", file_id: null, label: "변경 3행 · 인상 2 · 신규 1" }],
      }),
      step("summarize", "running", 44, null, { location: "external", model_calls: 1 }),
      step("save", "pending", 0, null),
    ],
    failure: null,
  },
  "quotes-2026-11-25": {
    id: "quotes-2026-11-25",
    status: "SCOPE_MISMATCH",
    created_at: iso("2026-11-25", "15:00"),
    summary: "",
    source_url: "https://portal.example.com/quotes",
    source_file_id: null,
    steps: [
      step("open", "done", 0, 2),
      step("read", "stopped", 2, null, {
        outputs: [{ kind: "screenshot", file_id: "s2", label: "멈춘 순간의 화면" }],
      }),
      step("compare", "skipped", 0, null),
      step("summarize", "skipped", 0, null),
      step("save", "skipped", 0, null),
    ],
    failure: {
      stopped_step: "read",
      screenshot_file_id: "s2",
      captured_at: iso("2026-11-25", "15:01", 12),
      guess: {
        text: "견적표가 페이지 아래쪽으로 옮겨진 것 같아요. 저장된 읽기 범위 자리에 ‘견적 양식 개편 안내’ 배너가 보여요.",
        evidence: "아래쪽 표의 머리글 ‘품목 · 단가 · 수량 · 납기’",
        engine: "VLM",
        on_device: true,
      },
    },
  },
  "bids-2026-11-26": {
    id: "bids-2026-11-26",
    status: "WAITING_AUTH",
    created_at: iso("2026-11-26", "09:00"),
    summary: "",
    source_url: "https://bids.example.com",
    source_file_id: null,
    steps: [
      step("open", "running", 0, null),
      step("read", "pending", 0, null),
      step("compare", "pending", 0, null),
      step("summarize", "pending", 0, null),
      step("save", "pending", 0, null),
    ],
    failure: null,
  },
};

/** Redacted portal screenshot used as the failure evidence sample. */
export const sampleScreenshot = `data:image/svg+xml;utf8,${encodeURIComponent(
  `<svg xmlns="http://www.w3.org/2000/svg" width="640" height="360" viewBox="0 0 640 360"><rect width="640" height="360" fill="#f3f2ee"/><rect width="640" height="32" fill="#e9e8e4"/><circle cx="16" cy="16" r="5" fill="#c2c0bc"/><circle cx="32" cy="16" r="5" fill="#c2c0bc"/><text x="52" y="21" font-family="monospace" font-size="13" fill="#555555">portal.example.com/quotes</text><rect x="24" y="52" width="592" height="16" rx="2" fill="#d9d7d4"/><rect x="24" y="88" width="592" height="56" rx="4" fill="#ffffff" stroke="#9f2d30" stroke-width="3" stroke-dasharray="8 6"/><text x="40" y="114" font-family="sans-serif" font-size="15" font-weight="600" fill="#0b0b0b">견적 양식 개편 안내</text><rect x="40" y="124" width="320" height="8" rx="2" fill="#e9e8e4"/><rect x="24" y="172" width="592" height="148" rx="4" fill="#ffffff" stroke="#77716c" stroke-width="2" stroke-dasharray="4 4"/><rect x="24" y="172" width="592" height="28" fill="#e9e8e4"/><text x="40" y="191" font-family="sans-serif" font-size="13" font-weight="600" fill="#0b0b0b">품목        단가        수량        납기</text><rect x="40" y="216" width="560" height="10" rx="2" fill="#c2c0bc"/><rect x="40" y="244" width="560" height="10" rx="2" fill="#c2c0bc"/><rect x="40" y="272" width="560" height="10" rx="2" fill="#c2c0bc"/></svg>`,
)}`;
