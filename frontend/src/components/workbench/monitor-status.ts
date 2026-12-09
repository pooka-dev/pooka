/** Labels and guidance for the run statuses the room monitor records. */

const labels: Record<string, string> = {
  NOTICE_CONFIRMATION_REQUIRED: "공지 확인 필요",
  NOTICE_SUPERSEDED: "최근 회차에서 확정됨",
  CHECKLIST_POSTED: "체크리스트 게시",
  REMINDER_POSTED: "알림 게시",
  ROOM_REVIEW_READY: "검토 자료 준비",
  ROOM_SUMMARY_READY: "발췌 요약 완료",
  DOCUMENT_DRAFT_READY: "문서 초안 준비",
  DOCUMENT_REVIEW_REQUIRED: "문서 근거 확인 필요",
  TASK_SOURCE_UNAVAILABLE: "방 자료 다시 선택",
  OCR_MISSING: "로컬 OCR 설치 필요",
  OCR_UNCERTAIN: "이미지 판독 결과 확인 필요",
  SUMMARY_FAILED: "변경분 요약 실패",
  SUMMARIZING: "변경분 요약 중",
  RUNNING_PROMPT: "프롬프트 실행 중",
  PROMPT_COMPLETED: "프롬프트 완료",
  PROMPT_FAILED: "프롬프트 실행 실패",
  RUNNER_UNAVAILABLE: "실행기 연결 필요",
  PROMPT_REVOKED: "예약 설정 변경으로 중단",
  PROMPT_LEASE_SHORT: "실행 시간 부족",
  BASELINE_SAVED: "기준 페이지 저장",
  CHANGED: "변경 감지",
  CHROME_MISSING: "Chrome 설치 필요",
  CHROME_TAB_CLOSED: "Chrome 작업 탭이 닫힘",
  BROWSER_MISSING: "ego-lite 설치 필요",
  BROWSER_ERROR: "브라우저 연결 오류",
  INCOMPLETE: "읽기 범위 확인 필요",
  STORAGE_FULL: "저장 한도 도달",
  INTERRUPTED: "앱 종료로 중단",
  EXPIRED: "확인 시간 만료",
  QUEUED: "실행 대기",
  PROTECTION_BLOCKED: "개인정보 검사로 중단",
  WAITING_CAPTCHA: "CAPTCHA 확인 대기",
  SKIPPED_CAPTCHA: "CAPTCHA로 건너뜀",
  WAITING_AUTH: "로그인 대기",
  READY: "예약 대기",
  COLLECTED: "수집 완료",
  SKIPPED_MISSED: "놓친 예약 건너뜀",
  RUNNING: "예약 실행 중",
  DRAFT_READY: "초안 준비",
  SKIPPED_NO_CHANGE: "변경 없음",
  FAILED: "실패",
  CANCELED: "취소",
  CANCELLED: "취소",
  PAUSED: "일시 정지",
  SCOPE_MISMATCH: "계정·읽기 범위 확인 필요",
  EXTERNAL_CONSENT_REQUIRED: "외부 전송 확인 필요",
  RULES_ONLY_FREE_TEXT: "기기 내 요약 필요",
  SUMMARY_LEASE_SHORT: "요약 시간 부족",
  SUMMARY_REVOKED: "요약 설정 변경으로 중단",
};

/** What the user can do next. These runs sent nothing and kept the previous baseline. */
const guidance: Record<string, string> = {
  CHROME_TAB_CLOSED: "원래 Chrome 탭을 찾을 수 없습니다. 새 회차를 실행하세요.",
  SCOPE_MISMATCH:
    "계정 또는 읽기 범위를 확인하지 못해 비교를 중단했습니다. 예상 계정으로 다시 로그인하세요. 읽기 범위가 바뀌었다면 예약을 수정해 확인하세요.",
  EXTERNAL_CONSENT_REQUIRED:
    "외부 요약 전송 허용이 없어 변경분을 보내지 않았습니다. 선택한 회차에서 외부 전송을 확인하세요.",
  RULES_ONLY_FREE_TEXT:
    "검증된 NER 프로필이 없어 문장이 바뀐 변경분은 외부로 요약하지 않았습니다. 기기 내 요약 엔진을 쓰거나 검증된 한국어 NER 프로필을 설치하세요.",
  SUMMARY_LEASE_SHORT:
    "남은 실행 시간 안에 요약을 받을 수 없어 보내지 않았습니다. 지금 확인으로 다시 실행하세요.",
  SUMMARY_REVOKED:
    "요약을 보내기 전에 실행이 취소되었거나 예약 설정이 바뀌어 보내지 않았습니다. 필요하면 다시 실행하세요.",
  RUNNER_UNAVAILABLE:
    "선택한 실행기가 설치되지 않았거나 계정이 연결되어 있지 않습니다. 설정에서 실행기 연결을 확인한 뒤 다시 실행하세요.",
  PROMPT_REVOKED:
    "실행 직전에 예약이 취소되었거나 프롬프트·실행기 설정이 바뀌어 중단했습니다. 필요하면 다시 실행하세요.",
  PROMPT_LEASE_SHORT:
    "남은 실행 시간 안에 응답을 받을 수 없어 보내지 않았습니다. 지금 확인으로 다시 실행하세요.",
  PROMPT_FAILED:
    "예약 프롬프트 실행이 완료되지 않았습니다. 실행기 상태와 첨부 자료를 확인한 뒤 다시 실행하세요.",
  TASK_SOURCE_UNAVAILABLE:
    "선택한 방 자료나 수집 기준을 찾을 수 없어 실행을 중단했습니다. 예약을 수정해 자료를 다시 선택하세요.",
};

const promptGuidance: Partial<Record<string, string>> = {
  EXTERNAL_CONSENT_REQUIRED:
    "오늘 외부 프롬프트 전송 허용이 없어 실행하지 않았습니다. 선택한 회차에서 외부 전송을 확인하세요.",
  RULES_ONLY_FREE_TEXT:
    "검증된 NER 프로필이 없어 문장이 포함된 예약 프롬프트는 외부로 보내지 않았습니다. 로컬 모델을 사용하거나 검증된 한국어 NER 프로필을 설치하세요.",
};

export function monitorStatusLabel(code: string): string {
  return labels[code] ?? code;
}

export function monitorStatusGuidance(code: string, kind?: string | null): string | undefined {
  if (kind === "prompt" && code in promptGuidance) {
    return promptGuidance[code];
  }
  return guidance[code];
}

export function formatRunTime(value: string, timezone: string, locale?: string) {
  const date = new Date(value);
  try {
    return date.toLocaleString(locale, { timeZone: timezone, timeZoneName: "short" });
  } catch (error) {
    if (!(error instanceof RangeError)) throw error;
    return date.toLocaleString(locale, { timeZone: "UTC", timeZoneName: "short" });
  }
}
