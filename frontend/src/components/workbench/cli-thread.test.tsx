import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { apiClient } from "@/lib/api-client";
import { readCliChat, saveCliChatPreference } from "@/lib/cli-chat-preferences";
import { useCliRunGuardStore } from "@/stores/cli-run-guard-store";
import { CliThread } from "./cli-thread";

const room = "ded1c777-dfe9-44c8-9198-90d437ef4189";
const run = "0f1e2d3c-4b5a-4968-8776-655443322110";
const doctor = {
  runtimes: [
    {
      id: "claude",
      label: "Claude Code",
      model: "claude-opus-5-5",
      available: true,
      installed: true,
      protected: false,
      auth: "configured",
      location: "external",
      install_url: null,
      detail: "",
    },
    {
      id: "codex",
      label: "Codex",
      model: "gpt-6.2-astra",
      available: true,
    },
  ],
  priorities: { chat: ["claude", "codex"], document: [], web: [] },
};

vi.mock("@/lib/api-client", () => ({
  apiClient: {
    get: vi.fn(async (path: string) => (path.includes("doctor") ? doctor : { messages: [] })),
    put: vi.fn(async () => ({})),
  },
}));

const encoder = new TextEncoder();
const line = (value: object) => encoder.encode(JSON.stringify(value) + "\n");
let chat: ReadableStreamDefaultController<Uint8Array> | null;
let posts: number;
let sent: Record<string, unknown>[];
let views: string[];
let fetchSpy: { mockRestore: () => void };

beforeEach(() => {
  chat = null;
  posts = 0;
  sent = [];
  views = [];
  vi.mocked(apiClient.put).mockClear();
  fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    if (url.endsWith("/cli-chat") && init?.method === "POST") {
      posts += 1;
      sent.push(JSON.parse(String(init.body)));
      const body = new ReadableStream<Uint8Array>({
        start(controller) {
          chat = controller;
          controller.enqueue(line({ type: "start", text: "", run, engine: "claude" }));
          controller.enqueue(line({ type: "text", text: "납품 예정일은 " }));
        },
      });
      init.signal?.addEventListener("abort", () => chat?.error(new DOMException("", "AbortError")));
      return new Response(body, { headers: { "Content-Type": "application/x-ndjson" } });
    }
    if (url.includes("/cli-runs/")) {
      views.push(url);
      return new Response(
        [
          { type: "hello", engine: "claude", phase: "running", first: 1, last: 3 },
          {
            type: "event",
            seq: 1,
            at: "t",
            source: "pooka",
            text: "실행기 연결 확인",
            phase: "running",
          },
          {
            type: "event",
            seq: 2,
            at: "t",
            source: "pooka",
            text: "CLI 응답 수신 시작",
            phase: "running",
          },
          { type: "event", seq: 3, at: "t", source: "cli", text: "[P1#ab] 확인", phase: "running" },
        ]
          .map((item) => JSON.stringify(item))
          .join("\n") + "\n",
        { headers: { "Content-Type": "application/x-ndjson" } },
      );
    }
    throw new Error("unexpected " + url);
  });
});

afterEach(() => {
  fetchSpy.mockRestore();
  useCliRunGuardStore.setState({ busy: false, pending: null });
});

async function send() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <CliThread initialRoom={room} createRoom={vi.fn()} roomTitle="납품 공지 확인">
        {null}
      </CliThread>
    </QueryClientProvider>,
  );
  const input = await screen.findByLabelText("CLI 입력");
  fireEvent.change(input, { target: { value: "공지 일정을 정리해 줘" } });
  fireEvent.click(await screen.findByRole("button", { name: "Claude Code로 보내기" }));
  return screen.findByRole("button", { name: "Claude Code 세션 보기" });
}

it("opens, closes and reopens the same attempt's output without sending again", async () => {
  const opener = await send();
  expect(screen.getByText("실행 중")).toBeInTheDocument();
  fireEvent.click(opener);
  const dialog = await screen.findByRole("dialog", { name: "Claude Code 터미널 출력" });
  await waitFor(() => expect(dialog).toHaveTextContent("[P1#ab] 확인"));
  expect(dialog).toHaveTextContent("납품 공지 확인 · 읽기 전용");
  fireEvent.click(screen.getByRole("button", { name: "터미널 출력 닫기" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  await waitFor(() => expect(opener).toHaveFocus());
  fireEvent.click(opener);
  await screen.findByRole("dialog");
  await waitFor(() => expect(views).toHaveLength(2));
  expect(views.every((url) => url.includes(`/rooms/${room}/cli-runs/${run}/events`))).toBe(true);
  expect(posts).toBe(1);
  fireEvent.click(screen.getByRole("button", { name: "터미널 출력 닫기" }));

  await act(async () => {
    chat?.enqueue(line({ type: "saving", text: "" }));
    chat?.enqueue(line({ type: "done", text: "" }));
    chat?.close();
  });
  await screen.findByText("답변 저장 완료");
  expect(screen.queryByRole("button", { name: "Claude Code 세션 보기" })).toBeNull();
  expect(posts).toBe(1);
});

it("asks before leaving a room with a running attempt", async () => {
  await send();
  const leave = vi.fn();
  act(() => useCliRunGuardStore.getState().guard(leave));
  expect(
    await screen.findByText("다른 방으로 이동하면 이 실행의 연결이 종료됩니다."),
  ).toBeVisible();
  expect(screen.getByRole("button", { name: "이 방에 머물기" })).toHaveFocus();
  fireEvent.click(screen.getByRole("button", { name: "이 방에 머물기" }));
  expect(leave).not.toHaveBeenCalled();
  act(() => useCliRunGuardStore.getState().guard(leave));
  fireEvent.click(await screen.findByRole("button", { name: "실행을 중단하고 이동" }));
  expect(leave).toHaveBeenCalledTimes(1);
});

it("keeps the draft and offers a runtime check when the CLI is refused before starting", async () => {
  fetchSpy.mockRestore();
  fetchSpy = vi
    .spyOn(globalThis, "fetch")
    .mockImplementation(async () =>
      Response.json(
        { detail: "claude auth login으로 Claude 구독 계정에 로그인하세요." },
        { status: 502 },
      ),
    );
  vi.mocked(apiClient.get)
    .mockImplementationOnce(async () => doctor)
    .mockImplementationOnce(async () => ({
      messages: [
        { role: "user", content: "이전 질문" },
        { role: "assistant", content: "이전 답변" },
      ],
    }));
  render(
    <QueryClientProvider client={new QueryClient()}>
      <CliThread initialRoom={room} createRoom={vi.fn()} roomTitle="납품 공지 확인">
        {null}
      </CliThread>
    </QueryClientProvider>,
  );
  const input = await screen.findByLabelText("CLI 입력");
  const recent = screen.getByRole("button", { name: "최근 대화 최대 1턴 포함" });
  fireEvent.click(recent);
  fireEvent.change(input, { target: { value: "로그인 확인용 초안" } });
  fireEvent.click(await screen.findByRole("button", { name: "Claude Code로 보내기" }));
  expect(await screen.findByText(/claude auth login/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "실행 환경 점검" })).toBeInTheDocument();
  await waitFor(() => expect(screen.getByLabelText("CLI 입력")).toHaveValue("로그인 확인용 초안"));
  expect(recent).toHaveAttribute("aria-pressed", "false");
  expect(screen.queryByRole("button", { name: /세션 보기$/ })).toBeNull();
});

it("does not stay busy when the user stops before the server accepted the attempt", async () => {
  fetchSpy.mockRestore();
  fetchSpy = vi
    .spyOn(globalThis, "fetch")
    .mockImplementation(
      (_input, init) =>
        new Promise<Response>((_resolve, reject) =>
          init?.signal?.addEventListener("abort", () => reject(new DOMException("", "AbortError"))),
        ),
    );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <CliThread initialRoom={room} createRoom={vi.fn()} roomTitle="납품 공지 확인">
        {null}
      </CliThread>
    </QueryClientProvider>,
  );
  fireEvent.change(await screen.findByLabelText("CLI 입력"), { target: { value: "합성" } });
  fireEvent.click(await screen.findByRole("button", { name: "Claude Code로 보내기" }));
  await screen.findByText("요청을 보내는 중");
  expect(useCliRunGuardStore.getState().busy).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "실행 중지" }));
  await screen.findByText("중지 요청 후 결과를 확인하지 못했습니다");
  expect(useCliRunGuardStore.getState().busy).toBe(false);
});

it("settles a stop during saving from the server's closed phase", async () => {
  await send();
  await act(async () => {
    chat?.enqueue(line({ type: "saving", text: "" }));
  });
  await screen.findByText("CLI 응답 완료 · 답변 저장 중");
  expect(useCliRunGuardStore.getState().busy).toBe(true);
  fetchSpy.mockRestore();
  let finish!: (result: Response) => void;
  const lastPhase = new Promise<Response>((resolve) => {
    finish = resolve;
  });
  fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    expect(String(input)).toContain(`/cli-runs/${run}/events?after=`);
    return lastPhase;
  });
  fireEvent.click(screen.getByRole("button", { name: "실행 중지" }));
  const sendNext = await screen.findByRole("button", { name: "Claude Code로 보내기" });
  const input = screen.getByLabelText("CLI 입력");
  fireEvent.change(input, { target: { value: "다음 질문" } });
  expect(input).toHaveValue("다음 질문");
  expect(sendNext).toBeDisabled();
  finish(
    new Response(
      [
        { type: "hello", engine: "claude", phase: "saving", first: 1, last: 5 },
        { type: "end", phase: "saved" },
      ]
        .map((item) => JSON.stringify(item))
        .join("\n") + "\n",
    ),
  );
  await screen.findByText("답변 저장 완료");
  expect(sendNext).toBeEnabled();
  expect(useCliRunGuardStore.getState().busy).toBe(false);
  expect(screen.getByRole("button", { name: "최근 대화 최대 1턴 포함" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});

it("uses the saved room selection and skips recent context for only one send", async () => {
  vi.mocked(apiClient.get)
    .mockImplementationOnce(async () => doctor)
    .mockImplementationOnce(async () => ({
      messages: [
        { role: "user", content: "이전 질문" },
        { role: "assistant", content: "이전 답변" },
      ],
      preferences: { engine: "codex", effort: "high" },
    }));
  render(
    <QueryClientProvider client={new QueryClient()}>
      <CliThread initialRoom={room} createRoom={vi.fn()}>
        {null}
      </CliThread>
    </QueryClientProvider>,
  );
  const input = await screen.findByLabelText("CLI 입력");
  const recent = screen.getByRole("button", { name: "최근 대화 최대 1턴 포함" });
  expect(screen.getByRole("button", { name: /실행기 설정 Codex · 높음/ })).toBeVisible();
  expect(recent).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(recent);
  fireEvent.change(input, { target: { value: "이번 질문만" } });
  expect(posts).toBe(0);
  fireEvent.click(screen.getByRole("button", { name: "Codex로 보내기" }));
  await waitFor(() =>
    expect(sent).toEqual([
      expect.objectContaining({
        engine: "codex",
        effort: "high",
        include_recent: false,
        allow_external: true,
        protected: false,
      }),
    ]),
  );
  expect(apiClient.put).not.toHaveBeenCalled();
  await act(async () => {
    chat?.enqueue(line({ type: "done", text: "" }));
    chat?.close();
  });
  expect(await screen.findByRole("button", { name: "최근 대화 최대 2턴 포함" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});

it("does not switch or dispatch when a saved runner is unavailable", async () => {
  vi.mocked(apiClient.get)
    .mockImplementationOnce(async () => ({
      ...doctor,
      runtimes: doctor.runtimes.map((item) => ({ ...item, available: item.id === "codex" })),
    }))
    .mockImplementationOnce(async () => ({
      messages: [],
      preferences: { engine: "claude", effort: "medium" },
    }));
  render(
    <QueryClientProvider client={new QueryClient()}>
      <CliThread initialRoom={room} createRoom={vi.fn()}>
        {null}
      </CliThread>
    </QueryClientProvider>,
  );
  const input = await screen.findByLabelText("CLI 입력");
  fireEvent.change(input, { target: { value: "보낼 초안" } });
  expect(await screen.findByText("Claude Code를 사용할 수 없습니다.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Claude Code로 보내기" })).toBeDisabled();
  fireEvent.keyDown(input, { key: "Enter" });
  expect(posts).toBe(0);
  expect(input).toHaveValue("보낼 초안");
  fireEvent.click(screen.getByRole("button", { name: /실행기 설정 Claude Code · 보통/ }));
  fireEvent.change(screen.getByRole("combobox", { name: "실행기" }), {
    target: { value: "codex" },
  });
  await waitFor(() =>
    expect(apiClient.put).toHaveBeenCalledWith(`/workbench/runtime/rooms/${room}/cli-preferences`, {
      engine: "codex",
      effort: "medium",
    }),
  );
  expect(posts).toBe(0);
});

it("reads a reopened room after its pending choice changes in order", async () => {
  const firstChoice = { engine: "claude", effort: "high" } as const;
  const secondChoice = { engine: "codex", effort: "low" } as const;
  let finishFirst!: () => void;
  const blockFirst = new Promise<void>((resolve) => {
    finishFirst = resolve;
  });
  vi.mocked(apiClient.get).mockClear();
  vi.mocked(apiClient.put).mockImplementationOnce(() => blockFirst);
  const first = saveCliChatPreference(room, firstChoice);
  const second = saveCliChatPreference(room, secondChoice);
  const reopened = readCliChat(room, new AbortController().signal);

  await waitFor(() => expect(apiClient.put).toHaveBeenCalledTimes(1));
  expect(apiClient.get).not.toHaveBeenCalled();
  finishFirst();
  await Promise.all([first, second, reopened]);

  const path = `/workbench/runtime/rooms/${room}/cli-preferences`;
  expect(apiClient.put).toHaveBeenNthCalledWith(1, path, firstChoice);
  expect(apiClient.put).toHaveBeenNthCalledWith(2, path, secondChoice);
  expect(apiClient.get).toHaveBeenCalledTimes(1);
});

it("includes newly completed recent context after refreshing the room history", async () => {
  const queryClient = new QueryClient();
  render(
    <QueryClientProvider client={queryClient}>
      <CliThread initialRoom={room} createRoom={vi.fn()}>
        {null}
      </CliThread>
    </QueryClientProvider>,
  );
  const input = await screen.findByLabelText("CLI 입력");
  expect(screen.queryByRole("button", { name: /최근 대화 최대/ })).toBeNull();
  vi.mocked(apiClient.get).mockImplementationOnce(async () => ({
    messages: [
      { role: "user", content: "다른 창의 질문" },
      { role: "assistant", content: "다른 창에서 저장된 답변" },
    ],
  }));
  await act(async () => {
    await queryClient.invalidateQueries({ queryKey: ["cli-transcript"] });
  });
  expect(await screen.findByRole("button", { name: "최근 대화 최대 1턴 포함" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  fireEvent.change(input, { target: { value: "이어서 질문" } });
  fireEvent.click(screen.getByRole("button", { name: "Claude Code로 보내기" }));
  await waitFor(() => expect(sent[0]).toMatchObject({ include_recent: true, recent_limit: 1 }));
});
