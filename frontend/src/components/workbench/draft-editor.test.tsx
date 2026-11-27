import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { apiClient } from "@/lib/api-client";
import { DraftEditor } from "./draft-editor";
import type { DocumentRun, RuntimeInfo } from "./shared";

const runtime: RuntimeInfo = {
  id: "managed",
  label: "외부 테스트",
  installed: true,
  auth: "configured",
  protected: true,
  available: true,
  location: "external",
  install_url: null,
  detail: "",
  model: "test",
};
const run: DocumentRun = {
  id: "unit",
  status: "READY",
  base_version_id: "v0",
  base_sha256: "hash",
  workbook_id: "book",
  source_id: "txt",
  targets: [{ target_ref: "t1", sheet: "기준", cell: "B2", expected_value: "샘플물류" }],
  evidence: [{ evidence_ref: "e1", text: "합성상호 납품 완료", location: "공지 1" }],
  diagnostics: [],
  changes: [],
  draft_file_id: null,
  is_current: false,
  workbook_filename: "fixture.xlsx",
  source_filename: "fixture.txt",
  created_at: "",
};
afterEach(() => vi.restoreAllMocks());
it("keeps a run-only alias out of SQLite and requires a new preview when its scope changes", async () => {
  vi.spyOn(apiClient, "get").mockImplementation(
    async <T,>(endpoint: string) =>
      (endpoint.endsWith("/doctor")
        ? { runtimes: [runtime], priorities: { document: ["managed"], web: [], chat: [] } }
        : []) as T,
  );
  const post = vi.spyOn(apiClient, "post").mockResolvedValue({
    preview_id: "private",
    expires_in_seconds: 90,
    payload: { messages: [{ role: "user", content: "[O1#a7] 납품 완료" }] },
    destination: "https://inference.example.test/v1/chat/completions",
    body: '{"messages":[{"role":"user","content":"[O1#a7] 납품 완료"}]}',
    body_sha256: "0".repeat(64),
    body_bytes: 64,
  });
  const save = vi.spyOn(apiClient, "put").mockResolvedValue(undefined);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <DraftEditor run={run} roomId="room" path="/unit" refresh={async () => {}} />
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByLabelText(/합성상호 납품 완료/));
  fireEvent.click(screen.getByText("이번 작업의 별칭 확인", { exact: true }));
  fireEvent.change(await screen.findByLabelText("별칭", { exact: true }), {
    target: { value: "합성상호" },
  });
  fireEvent.change(screen.getByLabelText("기준 표기", { exact: true }), {
    target: { value: "샘플물류" },
  });
  fireEvent.click(screen.getByRole("button", { name: "이번 작업에만 적용" }));
  expect(save).not.toHaveBeenCalled();
  fireEvent.click(await screen.findByRole("button", { name: "전송 내용 미리보기" }));
  const consent = await screen.findByRole("checkbox", { name: /전송하는 데 동의/ });
  expect(post).toHaveBeenCalledWith("/unit/preview", {
    engine: "managed",
    evidence_refs: ["e1"],
    allow_external: false,
    additional_aliases: [{ alias: "합성상호", canonical: "샘플물류", kind: "ORG" }],
  });
  fireEvent.click(consent);
  fireEvent.click(screen.getByRole("button", { name: "보류" }));
  await waitFor(() =>
    expect(screen.queryByRole("button", { name: "승인한 내용으로 실행" })).toBeNull(),
  );
  expect(post).toHaveBeenCalledTimes(1);
});

it("invalidates an approved preview on workbook-column rule changes and blocks a changed header", async () => {
  const path = "/workbench/conversations/room/documents/runs/unit/column-rules";
  const target = {
    target_ref: "t1",
    column: "B",
    header_row: 1,
    header_label: "담당자",
    kind: null as string | null,
    state: "UNSET",
  };
  let rule = { ...target };
  vi.spyOn(apiClient, "get").mockImplementation(
    async <T,>(url: string) =>
      (url.endsWith("/doctor")
        ? { runtimes: [runtime], priorities: { document: ["managed"], web: [], chat: [] } }
        : url === path
          ? [rule]
          : []) as T,
  );
  vi.spyOn(apiClient, "post").mockResolvedValue({
    preview_id: "first",
    expires_in_seconds: 90,
    payload: { messages: [] },
    destination: "https://inference.example.test/v1/chat/completions",
    body: '{"messages":[]}',
    body_sha256: "0".repeat(64),
    body_bytes: 15,
  });
  const put = vi.spyOn(apiClient, "put").mockImplementation(async <T,>() => {
    rule = { ...target, kind: "PER", state: "ACTIVE" };
    return [rule] as T;
  });
  const remove = vi.spyOn(apiClient, "delete").mockImplementation(async <T,>() => {
    rule = { ...target };
    return [rule] as T;
  });
  const client = new QueryClient();
  render(
    <QueryClientProvider client={client}>
      <DraftEditor path="/unit" roomId="room" run={run} refresh={async () => {}} />
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByLabelText(/합성상호 납품 완료/));
  const preview = await screen.findByRole("button", { name: "전송 내용 미리보기" });
  await waitFor(() => expect(preview).toBeEnabled());
  fireEvent.click(preview);
  fireEvent.click(await screen.findByRole("checkbox", { name: /전송하는 데 동의/ }));
  fireEvent.click(screen.getByText("기억할 보호 열", { exact: true }));
  fireEvent.change(screen.getByRole("combobox", { name: "보호 유형" }), {
    target: { value: "PER" },
  });
  fireEvent.click(screen.getByRole("button", { name: "이 방에서 보호 열 기억" }));
  expect(await screen.findByRole("button", { name: "보호 열 해제" })).toBeEnabled();
  expect(put).toHaveBeenCalledWith(path + "/t1", { kind: "PER", header_row: 1 });
  expect(screen.queryByRole("button", { name: "승인한 내용으로 실행" })).toBeNull();
  rule = { ...rule, state: "CHANGED", header_label: "금액" };
  await client.refetchQueries();
  expect(await screen.findByText(/머리글을 확인해야 실행/)).toBeVisible();
  expect(screen.getByRole("button", { name: "전송 내용 미리보기" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "보호 열 해제" }));
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "전송 내용 미리보기" })).toBeEnabled(),
  );
  expect(remove).toHaveBeenCalledWith(path + "/t1");
});
