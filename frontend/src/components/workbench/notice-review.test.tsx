import { useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { apiClient } from "@/lib/api-client";
import type { NoticeCandidate, NoticeScope, RoomSource } from "@/lib/schedule/contract";
import { NoticeManagement } from "./notice-management";
import { NoticeRun } from "./notice-run";
import { NoticeScopeFields } from "./notice-scope";

afterEach(() => vi.restoreAllMocks());

const room = "sample-room";
const path = "/workbench/conversations/" + room + "/monitors/prices";
const scope: NoticeScope = {
  origin: "합성 구매 포털",
  vendor: "합성 상사",
  workbook_id: "book",
  targets: [{ item: "T-17", sheet: "Sheet1", cell: "B4" }],
  source_ids: ["notice"],
};
const files: RoomSource[] = [
  { id: "book", filename: "장부.xlsx", format: "workbook" },
  { id: "notice", filename: "단가.txt", format: "text" },
  { id: "other", filename: "다른장부.xlsx", format: "workbook" },
];

function candidate(id: string, reason: string): NoticeCandidate {
  return {
    id,
    filename: id + ".txt",
    reason,
    origin: "",
    vendor: "",
    revision: "",
    prices: {},
    posted: null,
    start: null,
    end: null,
    withdrawn: null,
    replaces: "",
  };
}

it("shows dismissed evidence and confirms exclusion before preparing the original occurrence", async () => {
  const patch = vi.spyOn(apiClient, "patch").mockResolvedValue({});
  const post = vi.spyOn(apiClient, "post").mockResolvedValue({});
  const refresh = vi.fn().mockResolvedValue(undefined);
  const occurrence = path + "/runs/january";
  render(
    <QueryClientProvider client={new QueryClient()}>
      <NoticeRun
        review={{
          business_date: "2031-01-31",
          reason: "OVERSIZED",
          version: "january-v1",
          selected: {},
          candidates: [candidate("large", "OVERSIZED"), candidate("removed", "DISMISSED")],
        }}
        scope={scope}
        status="NOTICE_CONFIRMATION_REQUIRED"
        path={occurrence}
        rulePath={path}
        enabled
        refresh={refresh}
      />
    </QueryClientProvider>,
  );
  expect(screen.getByText("해제됨")).toBeVisible();
  expect(screen.getByRole("link", { name: "removed.txt" })).toBeVisible();
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "이 예약에서 제외" }));
  const dialog = screen.getByRole("dialog", { name: "이 예약에서 제외할까요?" });
  expect(within(dialog).getByText(/같은 내용의 첨부를 비교 대상에서 제외/)).toBeVisible();
  expect(within(dialog).getByRole("button", { name: "취소" })).toHaveFocus();
  expect(patch).not.toHaveBeenCalled();
  await user.click(screen.getByRole("button", { name: "제외하고 이 회차 다시 준비" }));
  await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
  expect(patch).toHaveBeenCalledWith(path + "/notices", {
    confirmed: true,
    register_ids: [],
    remove_ids: ["large"],
  });
  expect(post).toHaveBeenCalledWith(occurrence + "/notice-review", { version: "january-v1" });
});

it("names every referencing room schedule and focuses the detach preview before confirming", async () => {
  vi.spyOn(apiClient, "get").mockResolvedValue(files);
  const patch = vi.spyOn(apiClient, "patch").mockResolvedValue({});
  const refresh = vi.fn().mockResolvedValue(undefined);
  const rules = [
    { name: "단가 반영", task: { notice_scope: scope } },
    { name: "금요일 검토", task: { source_id: "notice" } },
    { name: "다른 자료 요약", task: { source_id: "other" } },
  ];
  render(
    <QueryClientProvider client={new QueryClient()}>
      <NoticeManagement
        room={room}
        roomRules={rules}
        path={path}
        scope={scope}
        timezone="Asia/Seoul"
        refresh={refresh}
      />
    </QueryClientProvider>,
  );
  const user = userEvent.setup();
  await user.click(screen.getByText("공지 등록 관리"));
  await user.selectOptions(await screen.findByRole("combobox", { name: /단가.txt/ }), "detach");
  await user.click(screen.getByRole("button", { name: "등록 변경 확인" }));
  expect(screen.getByRole("heading", { name: "등록 변경 확인" })).toHaveFocus();
  expect(screen.getByText("이 첨부를 사용하는 예약 · 단가 반영, 금요일 검토")).toBeVisible();
  expect(screen.queryByText(/다른 자료 요약/)).toBeNull();
  expect(patch).not.toHaveBeenCalled();
  await user.click(screen.getByRole("button", { name: "다시 편집" }));
  expect(patch).not.toHaveBeenCalled();
  await user.click(screen.getByRole("button", { name: "등록 변경 확인" }));
  await user.click(screen.getByRole("button", { name: "공지 등록 변경 확정" }));
  await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
  expect(patch).toHaveBeenCalledWith(path + "/notices", {
    confirmed: true,
    detach_ids: ["notice"],
    remove_ids: [],
    register_ids: [],
  });
});

it("removes the chosen workbook from source choices and keeps explicit per-item cells", () => {
  function Editor() {
    const [draft, setDraft] = useState({ ...scope, source_ids: ["other", "notice"] });
    return <NoticeScopeFields scope={draft} change={setDraft} files={files} />;
  }
  render(<Editor />);
  fireEvent.change(screen.getByRole("combobox", { name: /대상 XLSX/ }), {
    target: { value: "other" },
  });
  expect(screen.queryByRole("checkbox", { name: "다른장부.xlsx" })).toBeNull();
  expect(screen.getByRole("checkbox", { name: "단가.txt" })).toBeChecked();
  fireEvent.click(screen.getByRole("button", { name: "대상 셀 추가" }));
  expect(screen.getAllByLabelText("시트").map((e) => (e as HTMLInputElement).value)).toEqual([
    "Sheet1",
    "Sheet1",
  ]);
  expect(screen.getAllByLabelText("셀").map((e) => (e as HTMLInputElement).value)).toEqual([
    "B4",
    "",
  ]);
});
