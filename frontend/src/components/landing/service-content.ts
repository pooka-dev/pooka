import { CalendarClock, FileSpreadsheet, ScanText, type LucideIcon } from "lucide-react";

type Copy = { ko: string; en: string };
type ServiceExample = {
  id: string;
  icon: LucideIcon;
  name: Copy;
  description: Copy;
  document: Copy;
  rows: { label: Copy; value: Copy; previous?: Copy }[];
  status: Copy;
};

export const serviceHeading = {
  ko: "pooka로 하는 일",
  en: "Working with pooka",
};

export const serviceExamples: ServiceExample[] = [
  {
    id: "document-review",
    icon: FileSpreadsheet,
    name: { ko: "문서 변경 검토", en: "Review a document change" },
    description: {
      ko: "한글 공지에 적힌 새 납품일을 Excel 현황표와 대조하고, 바꿀 셀을 확인한 뒤 사본을 확정합니다.",
      en: "Compare a delivery notice with your spreadsheet. Review the cell that needs to change, then approve a new copy.",
    },
    document: { ko: "납품현황.xlsx", en: "Delivery schedule.xlsx" },
    rows: [
      {
        label: { ko: "근거 문서", en: "Source" },
        value: { ko: "납기 변경 안내.hwpx", en: "Delivery notice.hwpx" },
      },
      {
        label: { ko: "변경할 셀", en: "Cell to update" },
        value: { ko: "납품 일정 · C12", en: "Deliveries · C12" },
      },
      {
        label: { ko: "납품일", en: "Delivery date" },
        previous: { ko: "11월 27일", en: "Nov 27" },
        value: { ko: "12월 2일", en: "Dec 2" },
      },
    ],
    status: { ko: "변경안 검토 중", en: "Awaiting review" },
  },
  {
    id: "privacy-preview",
    icon: ScanText,
    name: { ko: "보낼 내용 확인", en: "Preview what gets sent" },
    description: {
      ko: "문서에서 필요한 대목을 고릅니다. 기기에서 탐지한 연락처가 어떻게 가려졌는지 보고, 외부 전송을 결정합니다.",
      en: "Select an excerpt and see how contact details detected on your device are masked before you decide to send it.",
    },
    document: { ko: "문서 발췌 미리보기", en: "Document excerpt" },
    rows: [
      {
        label: { ko: "선택한 자료", en: "Selection" },
        value: { ko: "거래처 공지 · 한 문단", en: "Supplier notice · one paragraph" },
      },
      {
        label: { ko: "원문 이메일", en: "Original email" },
        value: { ko: "contact@example.org", en: "contact@example.org" },
      },
      {
        label: { ko: "전송할 표기", en: "In the excerpt" },
        value: { ko: "[PII:EMAIL_f32a7048c19d_01]", en: "[PII:EMAIL_f32a7048c19d_01]" },
      },
    ],
    status: { ko: "전송 전 확인", en: "Pending approval to send" },
  },
  {
    id: "scheduled-check",
    icon: CalendarClock,
    name: { ko: "정기 공지 확인", en: "Follow a recurring notice" },
    description: {
      ko: "매주 확인하는 공지에 시간을 정해 둡니다. PC가 깨어 있고 앱이 실행 중이면 지난번과 달라진 내용을 같은 방에서 볼 수 있습니다.",
      en: "Schedule a check on a page you revisit. While your computer is awake and pooka is running, changes appear in the same conversation.",
    },
    document: { ko: "협력사 공지 확인", en: "Supplier notice check" },
    rows: [
      {
        label: { ko: "반복 일정", en: "Schedule" },
        value: { ko: "매주 월요일 09:00", en: "Mondays at 09:00" },
      },
      {
        label: { ko: "확인할 곳", en: "Source" },
        value: { ko: "협력사 포털 · 공지사항", en: "Supplier portal · Notices" },
      },
      {
        label: { ko: "최근 결과", en: "Latest result" },
        value: { ko: "납품 일정 1건 변경", en: "One delivery date changed" },
      },
    ],
    status: { ko: "이번 회차 완료", en: "Check complete" },
  },
];
