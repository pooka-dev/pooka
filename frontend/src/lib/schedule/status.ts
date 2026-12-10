import type { OccurrenceStatus } from "./contract";

/** List grouping used by the day timeline, filters and sort order. */
export type ScheduleGroup = "attention" | "running" | "scheduled" | "done";

/** Chip treatment from the design system (status text on a 10% tint). */
export type ScheduleTone = "warning" | "danger" | "success" | "neutral";

export interface ScheduleStatusInfo {
  group: ScheduleGroup;
  tone: ScheduleTone;
  /** Korean label; matches the existing monitor panel wording. */
  label: string;
  /** True when the backend did not send a known code. */
  unknown?: boolean;
}

const STATUS: Record<OccurrenceStatus, Omit<ScheduleStatusInfo, "unknown">> = {
  NOTICE_CONFIRMATION_REQUIRED: {group:"attention",tone:"warning",label:"공지 확인 필요"},
  NOTICE_SUPERSEDED: {group:"done",tone:"neutral",label:"최근 회차에서 확정됨"},
  WAITING_CAPTCHA: { group: "attention", tone: "warning", label: "CAPTCHA 확인 대기" },
  SKIPPED_CAPTCHA: { group: "done", tone: "neutral", label: "CAPTCHA로 건너뜀" },
  WAITING_AUTH: { group: "attention", tone: "warning", label: "로그인 대기" },
  SKIPPED_MISSED: { group: "attention", tone: "warning", label: "놓친 예약 건너뜀" },
  EXPIRED: { group: "attention", tone: "warning", label: "확인 시간 만료" },
  INCOMPLETE: { group: "attention", tone: "warning", label: "읽기 범위 확인 필요" },
  SCOPE_MISMATCH: { group: "attention", tone: "warning", label: "읽기 범위 확인 필요" },
  CHROME_MISSING: { group: "attention", tone: "danger", label: "Chrome 설치 필요" },
  CHROME_TAB_CLOSED: { group: "attention", tone: "warning", label: "Chrome 작업 탭이 닫힘" },
  BROWSER_MISSING: { group: "attention", tone: "danger", label: "ego-lite 설치 필요" },
  BROWSER_ERROR: { group: "attention", tone: "danger", label: "브라우저 연결 오류" },
  STORAGE_FULL: { group: "attention", tone: "danger", label: "저장 한도 도달" },
  SUMMARY_FAILED: { group: "attention", tone: "danger", label: "변경분 요약 실패" },
  PROMPT_FAILED: { group: "attention", tone: "danger", label: "프롬프트 실행 실패" },
  RUNNER_UNAVAILABLE: { group: "attention", tone: "danger", label: "실행기 연결 필요" },
  PROMPT_REVOKED: { group: "attention", tone: "warning", label: "예약 설정 변경으로 중단" },
  PROMPT_LEASE_SHORT: { group: "attention", tone: "warning", label: "실행 시간 부족" },
  TASK_SOURCE_UNAVAILABLE: { group: "attention", tone: "warning", label: "방 자료 다시 선택" },
  INTERRUPTED: { group: "attention", tone: "warning", label: "앱 종료로 중단" },
  EXTERNAL_CONSENT_REQUIRED: { group: "attention", tone: "warning", label: "전송 확인 필요" },
  RULES_ONLY_FREE_TEXT: { group: "attention", tone: "warning", label: "기기 내 요약 필요" },
  SUMMARY_LEASE_SHORT: { group: "attention", tone: "warning", label: "요약 시간 부족" },
  SUMMARY_REVOKED: { group: "attention", tone: "warning", label: "요약 설정 변경으로 중단" },
  OCR_MISSING: { group: "attention", tone: "danger", label: "로컬 OCR 설치 필요" },
  OCR_UNCERTAIN: { group: "attention", tone: "warning", label: "이미지 판독 결과 확인 필요" },
  PROTECTION_BLOCKED: { group: "attention", tone: "danger", label: "개인정보 검사로 중단" },
  QUEUED: { group: "running", tone: "neutral", label: "실행 대기" },
  RUNNING: { group: "running", tone: "neutral", label: "페이지 확인 중" },
  SUMMARIZING: { group: "running", tone: "neutral", label: "변경분 요약 중" },
  RUNNING_PROMPT: { group: "running", tone: "neutral", label: "프롬프트 실행 중" },
  PROMPT_COMPLETED: { group: "done", tone: "success", label: "프롬프트 완료" },
  CHECKLIST_POSTED: { group: "done", tone: "success", label: "체크리스트 게시" },
  CHANGED: { group: "done", tone: "success", label: "변경 감지" },
  BASELINE_SAVED: { group: "done", tone: "success", label: "기준 페이지 저장" },
  COLLECTED: { group: "done", tone: "success", label: "수집 완료" },
  SKIPPED_NO_CHANGE: { group: "done", tone: "neutral", label: "변경 없음" },
  READY: { group: "scheduled", tone: "neutral", label: "예약 대기" },
  CANCELLED: { group: "scheduled", tone: "neutral", label: "취소" },
  PLANNED: { group: "scheduled", tone: "neutral", label: "예정" },
};

/** Unknown codes stay visible as their raw value on a neutral chip. */
export function describeScheduleStatus(code: string | null | undefined): ScheduleStatusInfo {
  if (code && code in STATUS) return STATUS[code as OccurrenceStatus];
  return { group: "scheduled", tone: "neutral", label: code || "상태 없음", unknown: true };
}

/** Sort order: what needs the user first, then live runs, upcoming and finished. */
export const SCHEDULE_GROUP_ORDER: readonly ScheduleGroup[] = [
  "attention",
  "running",
  "scheduled",
  "done",
];
