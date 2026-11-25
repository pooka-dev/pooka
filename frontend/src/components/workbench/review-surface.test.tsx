import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { ReviewSurface } from "./review-surface";
import type { DocumentRun } from "./shared";

const reviewId = "https://agent-kit.local/catalogs/document-review/v1/catalog.json";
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
  changes: [{ target_ref: "t1", value: 15000, evidence_refs: ["e1"] }],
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
it("falls back to trusted rows if a frame tries to bind the wrong run", () => {
  render(<ReviewSurface run={{ ...run, id: "other-run" }} />);
  expect(screen.queryByTestId("document-review-surface")).toBeNull();
  expect(screen.getByText("12000")).toBeVisible();
});
