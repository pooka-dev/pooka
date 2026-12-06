import type { Locale } from "@/lib/workspace-locale";

const copy = {
  section: ["외부 전송 확인", "Review external transfer"],
  preview: ["전송 내용 미리보기", "Preview outgoing content"],
  refresh: ["전송 내용 다시 확인", "Preview outgoing content again"],
  maskedBody: ["가명 처리된 내용", "Pseudonymized content"],
  scope: ["선택한 발췌", "Selected excerpts"],
  review: ["발췌를 확인하세요", "Review the excerpts"],
  ready: ["보낼 내용을 확인하세요", "Review what will be sent"],
  blocked: ["외부 전송이 차단되었습니다", "External sending is blocked"],
  expired: ["미리보기가 만료되었습니다", "The preview expired"],
  conflict: ["문서 버전이 바뀌었습니다", "The document version changed"],
  unavailable: ["미리보기를 준비하지 못했습니다", "The preview could not be prepared"],
  executeError: [
    "변경안 생성 중 오류가 발생했습니다",
    "An error occurred while creating the proposal",
  ],
  rulesOnly: [
    "검증된 탐지 프로필이 없어 문장이 포함된 발췌를 외부로 보낼 수 없습니다. 발췌를 줄이거나 기기 내 실행기를 선택하세요.",
    "Excerpts with prose require a verified detection profile for external sending. Reduce the excerpts or choose an on-device runner.",
  ],
  knownValue: [
    "가리기로 지정한 값이 남아 있습니다. 마스킹 표현과 보호 열을 확인하거나 발췌를 줄인 뒤 전송 내용을 다시 확인하세요.",
    "A value marked for masking remains. Check the masking terms and protected columns, or reduce the excerpts and preview again.",
  ],
  restrictedText: [
    "남은 자유문은 외부로 보낼 수 없습니다. 발췌를 줄이거나 기기 내 실행기를 선택하세요.",
    "The remaining prose cannot be sent externally. Reduce the excerpts or choose an on-device runner.",
  ],
  protection: [
    "개인정보 검사를 완료하지 못했습니다. 마스킹 표현과 발췌를 확인하거나 기기 내 실행기를 선택하세요.",
    "The privacy check could not finish. Check the masking terms and excerpts, or choose an on-device runner.",
  ],
  reviewWarning: [
    "가명 처리 후에도 인명·기관명·주소가 남을 수 있습니다. 남은 문장을 읽고, 필요한 표현을 가리거나 발췌를 줄이세요.",
    "Names, organizations, and addresses may remain after masking. Read the remaining text and mask terms or reduce the excerpts as needed.",
  ],
  conflictHelp: [
    "같은 방에서 최신 편집본과 작업 범위를 확인한 뒤 새 미리보기를 준비하세요.",
    "Check the latest edit and the selected excerpts in this room before preparing a fresh preview.",
  ],
  unavailableHelp: [
    "다시 시도하거나 발췌와 실행기 설정을 확인하세요.",
    "Try again or check the excerpts and runner settings.",
  ],
  structuredOnly: [
    "가명 토큰과 숫자·기호, 앱의 고정 문구만 남았습니다. 받는 주소와 내용을 확인한 뒤 전송에 동의하세요.",
    "Only pseudonym tokens, numbers, symbols, and fixed app text remain. Check the destination and content before you agree to send.",
  ],
  residualPlaces: ["남은 문장이 있는 위치", "Where text remains"],
  residualTarget: ["변경할 셀 설명", "Target cell description"],
  residualInstruction: ["요청 지시문", "Request instruction"],
  reviewed: [
    "남은 문장에서 추가로 가릴 정보가 있는지 확인했습니다.",
    "I checked the remaining text for information that needs masking.",
  ],
  cancel: ["미리보기 취소", "Cancel preview"],
  closed: [
    "미리보기를 닫았습니다. 발췌와 마스킹 표현을 유지했습니다.",
    "Preview closed. Your excerpts and masking terms were kept.",
  ],
  terms: ["마스킹 표현 추가", "Add masking terms"],
  evidence: ["발췌 다시 선택", "Change selected excerpts"],
  local: ["기기 내 실행기 선택", "Choose an on-device runner"],
  noLocal: [
    "사용 가능한 기기 내 실행기가 없습니다. 변경 값을 직접 입력할 수 있습니다.",
    "No on-device runner is available. You can enter the change manually.",
  ],
  localFailure: [
    "기기 내 실행에 실패했습니다. 변경 값을 직접 입력할 수 있습니다.",
    "The on-device run failed. You can enter the change manually.",
  ],
  latest: ["최신 편집본 확인", "Check latest edit"],
} as const;

export function outboundReviewText(locale: Locale, key: keyof typeof copy) {
  return copy[key][locale === "en" ? 1 : 0];
}
