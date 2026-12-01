import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ReviewSurface } from "./review-surface";
import type { DocumentRun } from "./shared";

const reviewId = "https://agent-kit.local/catalogs/document-review/v1/catalog.json";
const change = { target_ref: "t1", value: 15000, evidence_refs: ["e1"] };
const run: DocumentRun = {
  id: "test",
  status: "DRAFT_READY",
  base_version_id: "original",
  base_sha256: "hash",
  workbook_id: "book",
  source_id: "source",
  workbook_filename: "master.xlsx",
  source_filename: "notice.hwpx",
  created_at: "",
  is_current: false,
  draft_file_id: "draft",
  diagnostics: [],
  targets: [{ target_ref: "t1", sheet: "현황", cell: "B4", expected_value: 12000 }],
  changes: [change],
  evidence: [{ evidence_ref: "e1", location: "표 1", text: "가상 견적 15000" }],
  a2ui: [
    { version: "1.0", createSurface: { surfaceId: "run-test", catalogId: reviewId } },
    {
      version: "1.0",
      updateComponents: {
        surfaceId: "run-test",
        components: [{ id: "root", component: "VerifiedCellChange", targetRef: "t1" }],
      },
    },
  ],
};

it("resolves the opaque cell reference inside the local A2UI catalog", async () => {
  render(<ReviewSurface run={run} />);
  expect(await screen.findByTestId("document-review-surface")).toHaveTextContent("15000");
  expect(screen.getByText("가상 견적 15000")).toBeInTheDocument();
});
it.each([true, false])("binds cell selection to the correct target with A2UI enabled: %s", async (a2ui) => {
  const toggle = vi.fn();
  const item = a2ui ? run : { ...run, a2ui: [] };
  render(<ReviewSurface run={item} selection={{ excluded: new Set(), disabled: false, toggle }} />);
  const checkbox = await screen.findByRole("checkbox", { name: "현황 · B4 반영" });
  expect(checkbox).toBeChecked();
  fireEvent.click(checkbox);
  expect(toggle).toHaveBeenCalledWith("t1");
});

it("falls back to trusted rows if a frame tries to bind the wrong run", () => {
  render(<ReviewSurface run={{ ...run, id: "other-run" }} />);
  expect(screen.queryByTestId("document-review-surface")).toBeNull();
  expect(screen.getByText("12000")).toBeVisible();
});
it.each([
  ["unverified_row", ["ROW_KEY_EMPTY"], "공지 행의 식별 값이 비어 있어"],
  ["unverified_row", ["ROW_KEY_NOT_APPROVED"], "승인한 식별 값이 없어"],
  ["unverified_column", ["COLUMN_HEADER_MISSING"], "열 머리글이 없어"],
] as const)("warns before approval when a draft is %s (%s)", async (grounding, issues, text) => {
  const drafted = { ...run, changes: [{ ...change, grounding, grounding_issues: [...issues] }] };
  render(<ReviewSurface run={drafted} />);
  const note = await screen.findByRole("status");
  expect(note).toHaveTextContent(text);
  expect(note).toHaveTextContent("확정 전에 원문 행과 열을 확인하세요.");
});
it.each([
  ["ROW_KEY_STALE_BINDING", "승인한 행 라벨이 지금 Excel 행의 값과 달라"],
  ["ROW_KEY_AMBIGUOUS_COLUMN", "이름이 같은 열이 둘 이상"],
  ["ROW_KEY_MISMATCH", "근거 행의 식별 값이 대상 행과 다릅니다."],
  ["COLUMN_HEADER_AMBIGUOUS", "같은 머리글의 열이나 표가 둘 이상"],
  ["ROW_KEY_AMBIGUOUS_RECORD", "여러 행이 같은 식별 값을 써서"],
  ["COLUMN_LAYOUT_UNCLEAR", "배치(세로 항목표, 비교표, 표 안의 표 등)를 확인하지 못해"],
] as const)("explains why a change waits for review (%s)", async (issue, text) => {
  const waiting = {
    ...run,
    status: "REVIEW_REQUIRED" as const,
    draft_file_id: null,
    changes: [{ ...change, grounding: "unsupported" as const, grounding_issues: [issue] }],
  };
  render(<ReviewSurface run={waiting} />);
  const note = await screen.findByRole("status");
  expect(note).toHaveTextContent("검토가 필요한 이유");
  expect(note).toHaveTextContent(text);
  expect(note).not.toHaveTextContent("확정 전에");
});
it("shows no warning for a change grounded by its identifier", async () => {
  const verified = {
    ...run,
    changes: [
      { ...change, row_key: "V-001", grounding: "verified" as const, grounding_issues: [] },
    ],
  };
  render(<ReviewSurface run={verified} />);
  await screen.findByTestId("document-review-surface");
  expect(screen.queryByRole("status")).toBeNull();
});
it("shows one run notice instead of per-cell warnings when no identifier column is bound", () => {
  const second = { target_ref: "t2", sheet: "현황", cell: "B5", expected_value: 9000 };
  const unbound = {
    ...run,
    a2ui: [],
    diagnostics: ["ROW_KEY_UNBOUND"],
    targets: [...run.targets, second],
    changes: [
      { ...change, grounding: "unbound" as const, grounding_issues: [] },
      { ...change, target_ref: "t2", grounding: "unbound" as const, grounding_issues: [] },
    ],
  };
  render(<ReviewSurface run={unbound} />);
  expect(screen.getAllByRole("status")).toHaveLength(1);
  expect(screen.getByTestId("row-key-unbound")).toHaveTextContent("승인한 식별 열이 없어");
  expect(screen.getByText("9000")).toBeVisible();
});
it("shows the run notice for a run saved before the unbound diagnostic existed", () => {
  const legacy = {
    ...run,
    a2ui: [],
    diagnostics: [],
    changes: [{ ...change, grounding: "unbound" as const, grounding_issues: [] }],
  };
  render(<ReviewSurface run={legacy} />);
  expect(screen.getByTestId("row-key-unbound")).toHaveTextContent("승인한 식별 열이 없어");
});

it("distinguishes numbers, strings, and two kinds of empty cells", () => {
  render(
    <ReviewSurface
      run={{
        ...run,
        a2ui: [],
        targets: [
          { target_ref: "t1", sheet: "현황", cell: "B4", expected_value: 12 },
          { target_ref: "t2", sheet: "현황", cell: "B5", expected_value: null },
        ],
        changes: [
          { ...change, value: "0012" },
          { ...change, target_ref: "t2", value: "" },
        ],
      }}
    />,
  );
  expect(screen.getByText("12").closest("dd")).toHaveTextContent("숫자");
  expect(screen.getByText('"0012"').closest("dd")).toHaveTextContent("문자열");
  expect(screen.getByText("빈 셀")).toBeVisible();
  expect(screen.getByText('""').closest("dd")).toHaveTextContent("빈 문자열");
});
