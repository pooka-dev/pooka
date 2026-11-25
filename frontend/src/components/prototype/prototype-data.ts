import type { PrototypeDraft } from "./draft-card";
import type { PrototypeRun, PrototypeSchedule } from "./schedule-panel";

export type PrototypeSource = {
  id: string;
  title: string;
  detail: string;
  text: string;
};

export type PrototypeRoom = {
  id: string;
  title: string;
  description: string;
  icon: "office" | "contract" | "web" | "chat";
  schedule: PrototypeSchedule;
  sources: PrototypeSource[];
  runs: PrototypeRun[];
};

export const supplierDraft: PrototypeDraft = {
  id: "supplier-update",
  filename: "거래처_현황표_v13.xlsx",
  sheet: "거래처 현황",
  sourceTitle: "11월 납품 일정 변경 공지",
  changes: [
    { cell: "C14", field: "담당자", before: "김하늘", after: "이서윤" },
    { cell: "D14", field: "납품일", before: "11월 28일", after: "12월 5일" },
    { cell: "E14", field: "진행 상태", before: "납품 예정", after: "일정 변경" },
  ],
};

const defaultSchedule: PrototypeSchedule = { enabled: false, cadence: "weekly", weekday: 1, time: "09:00" };

export const initialRooms: [PrototypeRoom, ...PrototypeRoom[]] = [
  {
    id: "suppliers",
    title: "거래처 현황",
    description: "포털 공지의 변경을 확인하고 Excel 현황표를 갱신합니다.",
    icon: "office",
    schedule: { ...defaultSchedule, enabled: true },
    sources: [
      {
        id: "portal-notice",
        title: "거래처 포털",
        detail: "공지사항 · 납품 일정",
        text: "11월 납품 일정 변경 공지\n\n한빛테크의 납품일이 11월 28일에서 12월 5일로 변경되었습니다. 변경된 담당자는 이서윤입니다. 기존 출고 건에는 이 변경을 적용하지 않습니다.",
      },
      {
        id: "delivery-notice",
        title: "납품 일정 변경.hwp",
        detail: "첨부 문서 · 표 1",
        text: "표 1. 거래처 납품 일정\n\n한빛테크\n기존 납품일 11월 28일\n변경 납품일 12월 5일\n담당자 이서윤",
      },
    ],
    runs: [
      { id: "suppliers-nov25", time: "11월 25일 · 오전 9:00", status: "success", summary: "변경된 공지 1건에서 셀 3개 수정안을 만들었습니다." },
      { id: "suppliers-nov23", time: "11월 23일 · 오전 9:00", status: "no-change", summary: "이전 스냅샷과 비교해 공지 및 첨부에 변경이 없었습니다." },
      { id: "suppliers-nov16", time: "11월 16일 · 오전 9:00", status: "login-needed", summary: "거래처 포털의 세션이 만료되어 사용자 로그인을 기다렸습니다." },
    ],
  },
  {
    id: "contracts",
    title: "계약 갱신 검토",
    description: "갱신 예정 계약과 확인할 항목을 한 곳에서 검토합니다.",
    icon: "contract",
    schedule: { ...defaultSchedule, weekday: 4, time: "14:00" },
    sources: [],
    runs: [],
  },
  {
    id: "weekly-news",
    title: "주간 동향 메모",
    description: "등록한 자료에서 새 소식을 모아 정리합니다.",
    icon: "web",
    schedule: { ...defaultSchedule, enabled: true, cadence: "weekdays", time: "08:30" },
    sources: [{ id: "news-source", title: "업계 동향", detail: "공개 뉴스레터", text: "이번 회차의 공개 뉴스레터에서 확인한 업계 동향입니다." }],
    runs: [{ id: "weekly-nov25", time: "11월 25일 · 오전 8:30", status: "no-change", summary: "다시 확인할 새 자료가 없습니다." }],
  },
];

export function createPrototypeRoom(id: string): PrototypeRoom {
  return {
    id,
    title: "새 대화",
    description: "새 작업을 시작할 수 있습니다.",
    icon: "chat",
    schedule: { ...defaultSchedule },
    sources: [],
    runs: [],
  };
}
