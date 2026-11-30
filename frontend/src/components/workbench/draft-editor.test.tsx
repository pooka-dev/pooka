import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { apiClient } from "@/lib/api-client";
import { DraftEditor } from "./draft-editor";
import type { DocumentRun, RuntimeInfo } from "./shared";
import columnWire from "../../../../test-fixtures/column-rule-removal.json";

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
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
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
  const path = "/api/workbench/conversations/room/documents/runs/unit/column-rules";
  const saved = columnWire.save.rules[0]!;
  let rules = [
    { ...saved, kind: null as string | null, revision: null as string | null, state: "UNSET" },
  ];
  const confirmations: unknown[] = [];
  let inspectedRevision: string | null = null;
  let rejectImpact = false;
  let ruleReads = 0;
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    if (url.endsWith("/doctor")) {
      return Response.json({
        runtimes: [runtime],
        priorities: { document: ["managed"], web: [], chat: [] },
      });
    }
    if (url === "/api/unit/preview") {
      return Response.json({
        preview_id: "first",
        expires_in_seconds: 90,
        payload: { messages: [] },
        destination: "https://inference.example.test/v1/chat/completions",
        body: '{"messages":[]}',
        body_sha256: "0".repeat(64),
        body_bytes: 15,
      });
    }
    if (url === path && init.method === "GET") {
      ruleReads += 1;
      return Response.json(rules);
    }
    if (url === path + "/t1" && init.method === "PUT") {
      expect(JSON.parse(String(init.body))).toEqual(columnWire.save.request);
      rules = columnWire.save.rules;
      return Response.json(rules);
    }
    if (url === path + "/t1" && init.method === "DELETE") {
      const body = JSON.parse(String(init.body));
      confirmations.push(body);
      if (body.confirm) {
        expect(body).toEqual({
          ...columnWire.remove.request,
          expected_revision: inspectedRevision,
        });
        if (rejectImpact) {
          return Response.json(
            { code: "COLUMN_RULE_IMPACT_EXPIRED", detail: "영향 범위가 만료되었습니다." },
            { status: 409 },
          );
        }
        rules = columnWire.remove.rules;
      } else {
        inspectedRevision = rules[0]!.revision;
        expect(body).toEqual({ ...columnWire.inspect, expected_revision: inspectedRevision });
      }
      return Response.json({
        rules,
        impact: columnWire.impact,
        impact_token: body.confirm ? null : columnWire.impact_token,
      });
    }
    throw new Error(`Unexpected request ${init.method} ${url}`);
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
    target: { value: "AMT" },
  });
  fireEvent.click(screen.getByRole("button", { name: "이 방에서 보호 열 기억" }));
  expect(await screen.findByRole("button", { name: "보호 열 해제" })).toBeEnabled();
  expect(screen.queryByRole("button", { name: "승인한 내용으로 실행" })).toBeNull();
  const refreshedPreview = screen.getByRole("button", { name: "전송 내용 미리보기" });
  await waitFor(() => expect(refreshedPreview).toBeEnabled());
  fireEvent.click(refreshedPreview);
  fireEvent.click(await screen.findByRole("checkbox", { name: /전송하는 데 동의/ }));
  fireEvent.click(screen.getByRole("button", { name: "보호 열 해제" }));
  expect(await screen.findByText(/Sheet1.*B열/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "취소" }));
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "승인한 내용으로 실행" })).toBeEnabled(),
  );
  expect(confirmations).toEqual([columnWire.inspect]);
  rules = [{ ...saved, state: "CHANGED", header_label: "금액" }];
  await client.refetchQueries();
  expect(await screen.findByText(/머리글을 확인해야 실행/)).toBeVisible();
  expect(screen.getByRole("button", { name: "전송 내용 미리보기" })).toBeDisabled();
  const opener = screen.getByRole("button", { name: "보호 열 해제" });
  fireEvent.click(opener);
  expect(await screen.findByRole("alertdialog")).toBeVisible();
  expect(await screen.findByText(/Sheet1.*B열/)).toBeVisible();
  expect(screen.getByText(/2개/)).toBeVisible();
  expect(confirmations).toEqual([columnWire.inspect, columnWire.inspect]);
  fireEvent.click(screen.getByRole("button", { name: "취소" }));
  await waitFor(() => expect(opener).toHaveFocus());
  expect(screen.getByRole("button", { name: "전송 내용 미리보기" })).toBeDisabled();
  fireEvent.click(opener);
  await waitFor(() => expect(screen.getByRole("button", { name: "해제 확인" })).toBeEnabled());
  const nextRevision = "10000000-0000-4000-8000-000000000003";
  rules = [{ ...rules[0]!, revision: nextRevision }];
  await client.refetchQueries();
  expect(
    await screen.findByText("대화상자를 다시 열어 최신 영향 범위를 확인하세요."),
  ).toBeVisible();
  expect(screen.getByRole("button", { name: "해제 확인" })).toBeDisabled();
  expect(confirmations).toEqual([columnWire.inspect, columnWire.inspect, columnWire.inspect]);
  fireEvent.click(screen.getByRole("button", { name: "취소" }));
  await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());

  const latestInspection = { ...columnWire.inspect, expected_revision: nextRevision };
  const latestApproval = { ...columnWire.remove.request, expected_revision: nextRevision };
  fireEvent.click(screen.getByRole("button", { name: "보호 열 해제" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "해제 확인" })).toBeEnabled());
  const readsBeforeConfirm = ruleReads;
  rejectImpact = true;
  fireEvent.click(screen.getByRole("button", { name: "해제 확인" }));
  expect(
    await screen.findByText("영향 범위가 만료되었습니다.", { selector: "[role=alert]" }),
  ).toBeVisible();
  await waitFor(() => expect(ruleReads).toBeGreaterThan(readsBeforeConfirm));
  expect(screen.getByRole("button", { name: "해제 확인" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "취소" }));
  await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());

  rejectImpact = false;
  fireEvent.click(screen.getByRole("button", { name: "보호 열 해제" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "해제 확인" })).toBeEnabled());
  fireEvent.click(screen.getByRole("button", { name: "해제 확인" }));
  await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
  await waitFor(() => expect(screen.getByRole("combobox", { name: "통합문서 열" })).toHaveFocus());
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "전송 내용 미리보기" })).toBeEnabled(),
  );
  expect(confirmations).toEqual([
    columnWire.inspect,
    columnWire.inspect,
    columnWire.inspect,
    latestInspection,
    latestApproval,
    latestInspection,
    latestApproval,
  ]);
});
