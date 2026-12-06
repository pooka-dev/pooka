import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { ApiError, apiClient } from "@/lib/api-client";
import { DraftEditor } from "./draft-editor";
import { adaptOutboundPreview, type OutboundReviewAdapter } from "./outbound-review";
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
  const refreshedPreview = screen.getByRole("button", { name: "전송 내용 다시 확인" });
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
  expect(screen.getByRole("button", { name: "전송 내용 다시 확인" })).toBeDisabled();
  const opener = screen.getByRole("button", { name: "보호 열 해제" });
  fireEvent.click(opener);
  expect(await screen.findByRole("region", { name: "보호 열 규칙을 해제할까요?" })).toBeVisible();
  expect(await screen.findByText(/Sheet1.*B열/)).toBeVisible();
  expect(screen.getByText(/2개/)).toBeVisible();
  expect(confirmations).toEqual([columnWire.inspect, columnWire.inspect]);
  fireEvent.click(screen.getByRole("button", { name: "취소" }));
  await waitFor(() => expect(opener).toHaveFocus());
  expect(screen.getByRole("button", { name: "전송 내용 다시 확인" })).toBeDisabled();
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
  await waitFor(() => expect(screen.queryByRole("region", { name: "보호 열 규칙을 해제할까요?" })).toBeNull());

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
  await waitFor(() => expect(screen.queryByRole("region", { name: "보호 열 규칙을 해제할까요?" })).toBeNull());

  rejectImpact = false;
  fireEvent.click(screen.getByRole("button", { name: "보호 열 해제" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "해제 확인" })).toBeEnabled());
  fireEvent.click(screen.getByRole("button", { name: "해제 확인" }));
  await waitFor(() => expect(screen.queryByRole("region", { name: "보호 열 규칙을 해제할까요?" })).toBeNull());
  await waitFor(() => expect(screen.getByRole("combobox", { name: "통합문서 열" })).toHaveFocus());
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "전송 내용 다시 확인" })).toBeEnabled(),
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

const localRuntime: RuntimeInfo = { ...runtime, id: "local", label: "기기 내 테스트", location: "local" };
const preview = {
  preview_id: "synthetic-first",
  expires_in_seconds: 90,
  payload: { messages: [{ role: "user", content: "합성 회의록" }] },
  destination: "https://inference.example.test/v1/chat/completions",
  body: '{"messages":[{"role":"user","content":"합성 회의록"}]}',
  body_sha256: "0".repeat(64),
  body_bytes: 52,
};
const twoExcerpts: DocumentRun = {
  ...run,
  evidence: [...run.evidence, { evidence_ref: "e2", location: "공지 2", text: "합성 추가 발췌" }],
};

function mockDoctor(runtimes: RuntimeInfo[]) {
  vi.spyOn(apiClient, "get").mockImplementation(
    async <T,>(endpoint: string) =>
      (endpoint.endsWith("/doctor")
        ? { runtimes, priorities: { document: runtimes.map((entry) => entry.id), web: [], chat: [] } }
        : []) as T,
  );
}

function renderDraft(options: {
  reviewAdapter?: OutboundReviewAdapter;
  openLatestEdit?: () => Promise<unknown>;
} = {}) {
  const client = new QueryClient();
  const refresh = vi.fn().mockResolvedValue(undefined);
  const editor = (document: DocumentRun) => (
    <QueryClientProvider client={client}>
      <DraftEditor run={document} roomId="room" path="/unit" refresh={refresh} {...options} />
    </QueryClientProvider>
  );
  const { rerender } = render(editor(twoExcerpts));
  const clickPreview = async (again = false) => {
    const button = await screen.findByRole("button", {
      name: again ? "전송 내용 다시 확인" : "전송 내용 미리보기",
    });
    await waitFor(() => expect(button).toBeEnabled());
    await act(async () => { fireEvent.click(button); });
  };
  return { clickPreview, refresh, updateRun: (document: DocumentRun) => rerender(editor(document)) };
}

it("returns to terms and evidence with focus, preserves manual edits and only previews the reduced scope", async () => {
  mockDoctor([runtime, localRuntime]);
  const prepare = vi.fn().mockResolvedValue(adaptOutboundPreview(preview, { kind: "review-required" }));
  const execute = vi.fn();
  const { clickPreview } = renderDraft({ reviewAdapter: { prepare, execute } });
  const first = screen.getByLabelText(/합성상호 납품 완료/);
  const second = screen.getByLabelText(/합성 추가 발췌/);
  fireEvent.click(first);
  fireEvent.click(second);
  const manual = screen.getByText("변경 값 직접 입력", { selector: "summary" });
  fireEvent.click(manual);
  fireEvent.change(screen.getByRole("textbox", { name: "새 값" }), { target: { value: "합성 편집값" } });
  fireEvent.click(manual);
  await clickPreview();
  fireEvent.click(await screen.findByRole("checkbox", { name: /남은 문장에서/ }));
  fireEvent.click(screen.getByRole("checkbox", { name: /전송하는 데 동의/ }));
  const keyboard = userEvent.setup();
  screen.getByRole("button", { name: "마스킹 표현 추가" }).focus();
  await keyboard.keyboard("{Enter}");
  const terms = screen.getByRole("textbox", { name: "한 줄에 한 개 (최대 64개)" });
  expect(terms).toHaveFocus();
  expect(first).toBeChecked();
  expect(second).toBeChecked();
  expect(screen.queryByRole("button", { name: "승인한 내용으로 실행" })).toBeNull();
  await keyboard.type(terms, "Synthetic label");
  await clickPreview(true);
  fireEvent.click(await screen.findByRole("button", { name: "발췌 다시 선택" }));
  expect(first).toHaveFocus();
  fireEvent.click(second);
  await clickPreview(true);
  expect(await screen.findByRole("checkbox", { name: /남은 문장에서/ })).not.toBeChecked();
  expect(prepare).toHaveBeenLastCalledWith("/unit", {
    engine: "managed",
    evidence_refs: ["e1"],
    additional_terms: ["Synthetic label"],
  });
  fireEvent.click(screen.getByRole("button", { name: "미리보기 취소" }));
  expect(first).toBeChecked();
  expect(terms).toHaveValue("Synthetic label");
  fireEvent.click(screen.getByRole("button", { name: "변경 값 직접 입력" }));
  expect(screen.getByRole("combobox", { name: "자료형" })).toHaveFocus();
  expect(screen.getByRole("textbox", { name: "새 값" })).toHaveValue("합성 편집값");
  expect(execute).not.toHaveBeenCalled();
});

it("chooses a local runner explicitly and offers the same-room manual editor on local failure", async () => {
  mockDoctor([runtime, localRuntime]);
  const post = vi.spyOn(apiClient, "post").mockImplementation(async <T,>(endpoint: string) => {
    if (endpoint.endsWith("/preview")) {
      throw new ApiError(422, "개인정보 검사 시간이 초과되었습니다.", { code: "PROTECTION_BLOCKED" });
    }
    if (endpoint.endsWith("/execute")) throw new Error("Synthetic local failure");
    return run as T;
  });
  const { clickPreview, refresh } = renderDraft();
  const first = screen.getByLabelText(/합성상호 납품 완료/);
  fireEvent.click(first);
  await clickPreview();
  expect(await screen.findByRole("alert")).toHaveTextContent(/개인정보 검사 시간이 초과/);
  expect(screen.queryByRole("button", { name: "승인한 내용으로 실행" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "기기 내 실행기 선택" }));
  const runner = screen.getByRole("combobox", { name: /변경안을 제안할 실행기/ });
  expect(runner).toHaveFocus();
  expect(runner).toHaveValue("local");
  expect(post).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole("button", { name: "실행기로 변경안 생성" }));
  expect(await screen.findByText(/기기 내 실행에 실패했습니다/)).toBeVisible();
  expect(refresh).toHaveBeenCalledTimes(1);
  expect(post).toHaveBeenLastCalledWith("/unit/execute", {
    engine: "local",
    evidence_refs: ["e1"],
    allow_external: false,
  });
  fireEvent.click(screen.getByRole("button", { name: "변경 값 직접 입력" }));
  expect(screen.getByRole("combobox", { name: "자료형" })).toHaveFocus();
  expect(first).toBeChecked();
  fireEvent.change(screen.getByRole("textbox", { name: "새 값" }), { target: { value: "합성 직접 값" } });
  fireEvent.click(screen.getByRole("button", { name: "로컬 초안 생성" }));
  await waitFor(() =>
    expect(post).toHaveBeenLastCalledWith("/unit/propose", {
      schema_version: 1,
      changes: [{
        op: "set_cell_value",
        target_ref: "t1",
        value: "합성 직접 값",
        evidence_refs: ["e1"],
        basis: "direct",
      }],
    }),
  );
});

it("opens manual input after a block when no on-device runner is available", async () => {
  mockDoctor([runtime]);
  const prepare = vi.fn().mockResolvedValue(adaptOutboundPreview(null, { kind: "blocked", reason: "known-value" }));
  const execute = vi.fn();
  const { clickPreview } = renderDraft({ reviewAdapter: { prepare, execute } });
  fireEvent.click(screen.getByLabelText(/합성상호 납품 완료/));
  await clickPreview();
  const review = await screen.findByRole("region", { name: "외부 전송 확인" });
  expect(await within(review).findByText(/사용 가능한 기기 내 실행기가 없습니다/)).toBeVisible();
  expect(within(review).queryByRole("button", { name: "기기 내 실행기 선택" })).toBeNull();
  fireEvent.click(within(review).getByRole("button", { name: "변경 값 직접 입력" }));
  expect(screen.getByRole("combobox", { name: "자료형" })).toHaveFocus();
  expect(execute).not.toHaveBeenCalled();
});

it("hands a version conflict to the same-room edit callback and requires fresh approval on the new revision", async () => {
  mockDoctor([runtime]);
  const post = vi.spyOn(apiClient, "post")
    .mockRejectedValueOnce(new ApiError(409, "Synthetic stale revision", { code: "VERSION_CONFLICT" }))
    .mockResolvedValue(preview);
  const openLatestEdit = vi.fn().mockResolvedValue(undefined);
  const { clickPreview, updateRun } = renderDraft({ openLatestEdit });
  fireEvent.click(screen.getByLabelText(/합성상호 납품 완료/));
  await clickPreview();
  expect(await screen.findByRole("heading", { name: "문서 버전이 바뀌었습니다" })).toHaveFocus();
  fireEvent.click(screen.getByRole("button", { name: "최신 편집본 확인" }));
  expect(openLatestEdit).toHaveBeenCalledTimes(1);
  expect(post).toHaveBeenCalledTimes(1);
  updateRun({ ...twoExcerpts, edit_revision_id: "new-synthetic-revision" });
  expect(screen.getByLabelText(/합성상호 납품 완료/)).toBeChecked();
  await clickPreview(true);
  expect(await screen.findByRole("checkbox", { name: /전송하는 데 동의/ })).not.toBeChecked();
  expect(post).toHaveBeenCalledTimes(2);
});

it("sends only the preview identifier and reviewed scope through the current execute contract", async () => {
  mockDoctor([runtime]);
  const post = vi.spyOn(apiClient, "post").mockResolvedValue(preview);
  const { clickPreview } = renderDraft();
  fireEvent.click(screen.getByLabelText(/합성상호 납품 완료/));
  await clickPreview();
  expect(post).toHaveBeenCalledTimes(1);
  fireEvent.click(await screen.findByRole("checkbox", { name: /전송하는 데 동의/ }));
  fireEvent.click(screen.getByRole("button", { name: "승인한 내용으로 실행" }));
  await waitFor(() =>
    expect(post).toHaveBeenLastCalledWith("/unit/execute", {
      engine: "managed",
      evidence_refs: ["e1"],
      allow_external: true,
      preview_id: preview.preview_id,
    }),
  );
  expect(post).toHaveBeenCalledTimes(2);
});

it("asks for review and consent together when the server reports residual text", async () => {
  mockDoctor([runtime, localRuntime]);
  const post = vi.spyOn(apiClient, "post").mockResolvedValue({
    ...preview,
    confirmation: "review-and-consent",
    residual_text: [{ field: null, target_ref: null, evidence_ref: "e1" }],
  });
  const { clickPreview } = renderDraft();
  fireEvent.click(screen.getByLabelText(/합성상호 납품 완료/));
  await clickPreview();
  const review = await screen.findByRole("region", { name: "외부 전송 확인" });
  expect(within(review).getByRole("heading", { name: "발췌를 확인하세요" })).toBeVisible();
  expect(within(review).getByText("남은 문장이 있는 위치")).toBeVisible();
  for (const action of ["마스킹 표현 추가", "발췌 다시 선택", "기기 내 실행기 선택", "변경 값 직접 입력"]) {
    expect(within(review).getByRole("button", { name: action })).toBeVisible();
  }
  const consent = within(review).getByRole("checkbox", { name: /전송하는 데 동의/ });
  expect(consent).toBeDisabled();
  fireEvent.click(within(review).getByRole("checkbox", { name: /남은 문장에서/ }));
  fireEvent.click(consent);
  fireEvent.click(within(review).getByRole("button", { name: "승인한 내용으로 실행" }));
  await waitFor(() =>
    expect(post).toHaveBeenLastCalledWith("/unit/execute", {
      engine: "managed",
      evidence_refs: ["e1"],
      allow_external: true,
      preview_id: preview.preview_id,
      review_confirmation: {
        reviewed: true,
        body_sha256: preview.body_sha256,
        destination: preview.destination,
      },
    }),
  );
  expect(post).toHaveBeenCalledTimes(2);
});

it("keeps the single consent for a structured-only preview", async () => {
  mockDoctor([runtime]);
  const post = vi.spyOn(apiClient, "post").mockResolvedValue({ ...preview, confirmation: "consent", residual_text: [] });
  const { clickPreview } = renderDraft();
  fireEvent.click(screen.getByLabelText(/합성상호 납품 완료/));
  await clickPreview();
  expect(await screen.findByText(/가명 토큰과 숫자·기호, 앱의 고정 문구만 남았습니다/)).toBeVisible();
  expect(screen.queryByRole("checkbox", { name: /남은 문장에서/ })).toBeNull();
  fireEvent.click(screen.getByRole("checkbox", { name: /전송하는 데 동의/ }));
  fireEvent.click(screen.getByRole("button", { name: "승인한 내용으로 실행" }));
  await waitFor(() =>
    expect(post).toHaveBeenLastCalledWith("/unit/execute", {
      engine: "managed",
      evidence_refs: ["e1"],
      allow_external: true,
      preview_id: preview.preview_id,
    }),
  );
});

it("refreshes the run after an external execution fails", async () => {
  mockDoctor([runtime]);
  const prepare = vi.fn().mockResolvedValue(adaptOutboundPreview(preview));
  const execute = vi.fn().mockRejectedValue(new Error("Synthetic external failure"));
  const { clickPreview, refresh } = renderDraft({ reviewAdapter: { prepare, execute } });
  fireEvent.click(screen.getByLabelText(/합성상호 납품 완료/));
  await clickPreview();
  fireEvent.click(await screen.findByRole("checkbox", { name: /전송하는 데 동의/ }));
  fireEvent.click(screen.getByRole("button", { name: "승인한 내용으로 실행" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Synthetic external failure");
  expect(refresh).toHaveBeenCalledTimes(1);
});
