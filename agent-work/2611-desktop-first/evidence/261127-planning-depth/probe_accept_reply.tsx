// Historical observation on 2026-11-27. Use probe_accept_reply.sh to run this case.
// The API double commits an approval and loses its response. The product's DocumentPanel,
// mutation hook and read queries remain real. No external service or account is used.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { DocumentPanel } from "@/components/workbench/document-panel";

const transport = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api-client", () => ({ apiClient: transport }));
vi.mock("@/components/workbench/document-inputs", () => ({ DocumentInputs: () => null }));
vi.mock("@/components/workbench/file-pseudonym-panel", () => ({ FilePseudonymPanel: () => null }));
vi.mock("@/components/workbench/manual-change", () => ({ ManualChange: () => null }));
vi.mock("next/dynamic", () => ({ default: () => () => null }));

it("keeps approval available after losing the reply; checking the latest state recovers", async () => {
  const draft = {
    id: "review", status: "DRAFT_READY", workbook_id: "book", workbook_filename: "synthetic.xlsx",
    source_id: "notice", source_filename: "evidence.txt", base_version_id: "initial-version",
    draft_file_id: "prepared-copy", is_current: false, base_sha256: "a".repeat(64),
    targets: [{ target_ref: "target", sheet: "Sheet1", cell: "B4", expected_value: 12000 }],
    changes: [{ target_ref: "target", value: 17000, grounding: "verified", evidence_refs: ["quote"] }],
    evidence: [{ evidence_ref: "quote", location: "표 1", text: "17000" }],
    diagnostics: [], created_at: "2026-11-27",
  };
  const current = { ...draft, status: "APPROVED", is_current: true };
  let committed = false;
  const get = transport.get.mockImplementation(async (path: string) => {
    if (path.includes("current_only=true")) return committed ? [current] : [];
    if (path.includes("/documents/runs?limit=")) return [committed ? current : draft];
    throw new Error(`Unexpected read: ${path}`);
  });
  const post = transport.post.mockImplementation(async (path: string, body: unknown) => {
    expect(path).toBe("/workbench/conversations/room/documents/runs/review/approve");
    expect(body).toMatchObject({ base_version_id: draft.base_version_id });
    committed = true;
    throw new Error("synthetic response dropped");
  });

  render(
    <QueryClientProvider client={new QueryClient()}>
      <DocumentPanel roomId="room" files={[]} />
    </QueryClientProvider>,
  );
  const approve = await screen.findByRole("button", { name: "검토한 초안 확정" });
  const readsBeforeApproval = get.mock.calls.length;
  fireEvent.click(approve);
  expect(await screen.findByRole("alert")).toHaveTextContent("synthetic response dropped");
  expect(committed).toBe(true);
  expect(get.mock.calls.length - readsBeforeApproval).toBe(0);
  expect(approve).toBeEnabled();
  expect(screen.getByText("승인 대기")).toBeVisible();

  fireEvent.click(screen.getByRole("button", { name: "최신 상태 확인" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "검토한 초안 확정" })).toBeNull());
  expect(screen.getByText("현재 확정본")).toBeVisible();
  expect(post).toHaveBeenCalledTimes(1);
});
