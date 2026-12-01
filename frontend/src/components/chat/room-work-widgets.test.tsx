import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import type { DocumentRun } from "@/types/document-work";
import { MessageItem } from "./message-item";
import type { AttentionItem } from "@/components/workbench/attention";
import { documentState, representativeCell, RoomWorkWidgets } from "./room-work-widgets";
import { StatusWidget } from "./status-widget";

vi.mock("@/components/a2ui", () => ({ A2uiSurfaces: () => null }));

let sequence = 0;

function run(status: DocumentRun["status"]): DocumentRun {
  sequence += 1;
  return {
    id: `run-${sequence}`, status, base_version_id: "base", base_sha256: "", workbook_id: "book", source_id: "source",
    targets: [{ target_ref: "ref-b4", sheet: "Sheet1", cell: "B4", expected_value: "12/15" }],
    evidence: [], diagnostics: [],
    changes: [
      { target_ref: "ref-b4", value: "12/18", evidence_refs: [] },
      { target_ref: "ref-b7", value: null, evidence_refs: [] },
    ],
    draft_file_id: null, is_current: status === "APPROVED", workbook_filename: "현황표.xlsx",
    source_filename: "납품공지.hwpx", created_at: "2026-12-01T05:00:00Z",
  };
}

function waiting(item: DocumentRun): AttentionItem {
  return { kind: "document", room_id: "room", room_title: null, run_id: item.id, rule_id: null,
    title: item.workbook_filename, occurred_at: item.created_at };
}

it("names the room's document state from its latest run and the waiting checks", () => {
  const approved = run("APPROVED");
  const draft = run("DRAFT_READY");
  expect(documentState(run("READY"), approved, new Set(), true)?.kind).toBe("evidence");
  expect(documentState(run("EXECUTING"), approved, new Set(), true)?.kind).toBe("working");
  expect(documentState(draft, approved, new Set([draft.id]), true)?.kind).toBe("review");
  expect(documentState(draft, approved, new Set(), true)?.kind).toBe("stale");
  expect(documentState(draft, approved, new Set(), false)?.kind).toBe("checking");
  expect(documentState(run("FAILED"), approved, new Set(), true)?.kind).toBe("failed");
  expect(documentState(run("REJECTED"), approved, new Set(), true)).toEqual({ run: approved, kind: "approved" });
  expect(documentState(undefined, undefined, new Set(), true)).toBeNull();
});

it("shows the first proposed cell with its base value", () => {
  expect(representativeCell(run("DRAFT_READY"))).toBe("Sheet1!B4 · 12/15 → 12/18");
  expect(representativeCell({ ...run("DRAFT_READY"), changes: [] })).toBeNull();
});

it("opens review from a waiting proposal and never calls a waiting proposal stale before the check list is read", () => {
  const draft = run("DRAFT_READY");
  const onDocument = vi.fn();
  const props = { approved: undefined, onDocument, onAttention: vi.fn() };
  const { rerender } = render(<RoomWorkWidgets latest={draft} attention={[]} attentionFresh={false} {...props} />);
  expect(screen.getByRole("group", { name: "변경안 상태 확인 중" })).toBeInTheDocument();
  expect(screen.queryByText("기준 버전이 바뀌었습니다")).toBeNull();

  rerender(<RoomWorkWidgets latest={draft} attention={[waiting(draft)]} attentionFresh {...props} />);
  const card = screen.getByRole("group", { name: "셀 2개 검토 필요" });
  expect(card).toHaveTextContent("Sheet1!B4 · 12/15 → 12/18");
  fireEvent.click(screen.getByRole("button", { name: "변경안 검토" }));
  expect(onDocument).toHaveBeenCalledWith(draft.id, expect.any(HTMLButtonElement));

  rerender(<RoomWorkWidgets latest={draft} attention={[]} attentionFresh {...props} />);
  expect(screen.getByRole("group", { name: "기준 버전이 바뀌었습니다" })).toBeInTheDocument();
});

it("routes a waiting sign-in through the existing check and shows why it could not open", () => {
  const login: AttentionItem = { kind: "login", room_id: "room", room_title: null, run_id: "occurrence",
    rule_id: "rule", title: "거래처 포털 공지 확인", occurred_at: "2026-12-01T05:00:00Z" };
  const onAttention = vi.fn((_item: AttentionItem, _invoker: HTMLButtonElement, stay: (message?: string) => void) =>
    stay("이미 처리됐거나 더 이상 볼 수 없는 항목입니다."));
  render(<RoomWorkWidgets latest={undefined} approved={undefined} attention={[login]} attentionFresh
    onDocument={vi.fn()} onAttention={onAttention} />);
  fireEvent.click(screen.getByRole("button", { name: "예약 회차 열기" }));
  expect(onAttention).toHaveBeenCalledWith(login, expect.any(HTMLButtonElement), expect.any(Function));
  expect(screen.getByRole("alert")).toHaveTextContent("이미 처리됐거나 더 이상 볼 수 없는 항목입니다.");
});

it("labels a status card by its state and keeps one main action", () => {
  const onOpen = vi.fn();
  render(<StatusWidget kind="document" tone="attention" title="셀 2개 검토 필요" detail="현황표.xlsx"
    action={<button type="button" onClick={onOpen}>변경안 검토</button>} />);
  const card = screen.getByRole("group", { name: "셀 2개 검토 필요" });
  expect(card).toHaveAttribute("data-status-tone", "attention");
  fireEvent.click(screen.getByRole("button", { name: "변경안 검토" }));
  expect(onOpen).toHaveBeenCalledOnce();
});

it("shows two attachments and keeps the rest behind one control", () => {
  const files = ["a.xlsx", "b.hwpx", "c.pdf", "d.docx"].map((filename, index) => ({
    id: `file-${index}`, filename, mime_type: "application/octet-stream", size: 10,
  }));
  render(<MessageItem message={{
    id: "m1", role: "user", content: "파일 확인", timestamp: new Date(), files,
  } as never} />);
  expect(screen.getByText("a.xlsx")).toBeInTheDocument();
  expect(screen.queryByText("c.pdf")).toBeNull();
  const more = screen.getByRole("button", { name: "파일 2개 더 보기" });
  fireEvent.click(more);
  expect(screen.getByText("d.docx")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "파일 접기" })).toHaveAttribute("aria-expanded", "true");
});
