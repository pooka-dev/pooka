import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { TooltipProvider } from "@/components/ui/tooltip";
import { apiClient } from "@/lib/api-client";
import { readCliChat, saveCliChatPreference } from "@/lib/cli-chat-preferences";
import { useCliRunGuardStore } from "@/stores/cli-run-guard-store";
import { CliThread } from "./cli-thread";
import { createCliQueueMemory } from "./cli-message-queue";

const room = "ded1c777-dfe9-44c8-9198-90d437ef4189";
const run = "0f1e2d3c-4b5a-4968-8776-655443322110";
const preparedInput = 'Answer the final user message in this conversation.\n[{"role":"user","content":"[P1#ab] 확인"}]';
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

const upload = vi.hoisted(() => vi.fn());
vi.mock("@/lib/file-api", () => ({ uploadFile: upload, getFileUrl: (id: string) => `/api/files/${id}` }));

vi.mock("@/lib/api-client", () => ({
  apiClient: {
    get: vi.fn(async (path: string) => (path.includes("doctor") ? doctor : { messages: [] })),
    put: vi.fn(async () => ({})),
    post: vi.fn(),
  },
}));

const encoder = new TextEncoder();
const line = (value: object) => encoder.encode(JSON.stringify(value) + "\n");
let chat: ReadableStreamDefaultController<Uint8Array> | null;
let posts: number;
let sent: Record<string, unknown>[];
let views: string[];
let liveInput: boolean;
let connecting: boolean;
let replies: Record<string, unknown>[];
let acknowledge: (() => void) | undefined;
let followupResponse: Response | undefined;
let stopResult: "stopped" | undefined;
let fetchSpy: { mockRestore: () => void };
let pageDecisions: Record<string, unknown>[];

beforeEach(() => {
  chat = null;
  posts = 0;
  sent = [];
  views = [];
  liveInput = false;
  connecting = false;
  replies = [];
  acknowledge = undefined;
  followupResponse = undefined;
  stopResult = undefined;
  pageDecisions = [];
  vi.mocked(apiClient.put).mockClear();
  vi.mocked(apiClient.post).mockReset();
  fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    if (url.endsWith("/cli-input-plan") && init?.method === "POST") {
      return Response.json({ id: "selected", length: 12020, fragments: [
        { start: 0, end: 12000, preview: "가명 미리보기" },
        { start: 12000, end: 12020, preview: "나머지" },
      ] });
    }
    if (url.endsWith("/cli-chat") && init?.method === "POST") {
      posts += 1;
      sent.push(JSON.parse(String(init.body)));
      const body = new ReadableStream<Uint8Array>({
        start(controller) {
          chat = controller;
          controller.enqueue(line({ type: "start", text: "", run, engine: "claude",
            prepared_input: preparedInput, ...(liveInput ? { followup: "queued" } : {}) }));
          if (!connecting) controller.enqueue(line({ type: "text", text: "납품 예정일은 " }));
        },
      });
      init.signal?.addEventListener("abort", () => chat?.error(new DOMException("", "AbortError")));
      return new Response(body, { headers: { "Content-Type": "application/x-ndjson" } });
    }
    if (url.endsWith(`/cli-runs/${run}/input`) && init?.method === "POST") {
      replies.push(JSON.parse(String(init.body)));
      await new Promise<void>((resolve) => { acknowledge = resolve; });
      return followupResponse ?? Response.json({ queued: true, preview: "가명 처리한 추가 입력" });
    }
    if (url.endsWith(`/cli-runs/${run}/page-requests`) && init?.method === "POST") {
      pageDecisions.push(JSON.parse(String(init.body)));
      return Response.json({ decided: true });
    }
    if (url.includes("/cli-runs/")) {
      views.push(url);
      if (stopResult) {
        return new Response([
          { type: "hello", engine: "claude", phase: stopResult, first: 1, last: 1 },
          { type: "end", phase: stopResult },
        ].map((event) => JSON.stringify(event)).join("\n") + "\n");
      }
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

it("sends a pending message into the current run only on Send now and keeps the typed draft", async () => {
  liveInput = true;
  await send(document.createElement("div"));
  const input = screen.getByLabelText("CLI 입력");
  const action = await screen.findByRole("button", { name: "대기열에 추가" });
  expect(screen.queryByLabelText("실행에 입력 덧붙이기")).toBeNull();
  fireEvent.change(input, { target: { value: "추가로 정리해 주세요" } });
  fireEvent.keyDown(input, { key: "Enter", isComposing: true, keyCode: 229 });
  expect(screen.queryByRole("region", { name: "대기 중" })).toBeNull();
  expect(replies).toHaveLength(0);
  fireEvent.click(action);
  expect(input).toHaveValue("");
  const queued = within(screen.getByRole("region", { name: "대기 중" }));
  expect(queued.getByText("추가로 정리해 주세요")).toBeVisible();
  expect(replies).toHaveLength(0);
  const now = queued.getByRole("button", { name: "지금 보내기" });
  fireEvent.click(now);
  fireEvent.click(now);
  await waitFor(() => expect(replies).toHaveLength(1));
  expect(replies[0]).toEqual(expect.objectContaining({ text: "추가로 정리해 주세요" }));
  expect(posts).toBe(1);
  fireEvent.change(input, { target: { value: "다음 초안" } });
  await act(async () => acknowledge?.());
  expect(input).toHaveValue("다음 초안");
  expect(screen.queryByRole("region", { name: "대기 중" })).toBeNull();
  expect(screen.getByText("추가 입력을 받았습니다 · 가명 본문")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "전송 내용 확인" }));
  const comparison = within(await screen.findByRole("complementary", { name: "전송 내용" }));
  expect(comparison.getByRole("region", { name: "가명 전송값" }).textContent).toBe("가명 처리한 추가 입력");
  fireEvent.click(comparison.getByRole("button", { name: "원문" }));
  expect(comparison.getByRole("region", { name: "원문" }).textContent).toBe("추가로 정리해 주세요");
});

function queueMessage(text: string) {
  fireEvent.change(screen.getByLabelText("CLI 입력"), { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: "대기열에 추가" }));
}

async function finishReply() {
  const reply = chat;
  await act(async () => {
    reply?.enqueue(line({ type: "saving", text: "", run }));
    reply?.enqueue(line({ type: "done", text: "", run }));
    reply?.close();
  });
}

it("starts each pending message in order after the prior reply saves without clearing an in-progress draft", async () => {
  await send();
  queueMessage("첫 번째 대기 메시지");
  queueMessage("두 번째 대기 메시지");
  fireEvent.change(screen.getByLabelText("CLI 입력"), { target: { value: "계속 작성 중" } });
  expect(posts).toBe(1);
  await finishReply();
  await waitFor(() => expect(posts).toBe(2));
  expect(sent[1]?.text).toBe("첫 번째 대기 메시지");
  expect(screen.getByLabelText("CLI 입력")).toHaveValue("계속 작성 중");
  await finishReply();
  await waitFor(() => expect(posts).toBe(3));
  expect(sent[2]?.text).toBe("두 번째 대기 메시지");
  expect(screen.getByLabelText("CLI 입력")).toHaveValue("계속 작성 중");
});

it("checks local schedule intent during a run and only queues after a separate explicit action", async () => {
  await send();
  const text = "매일 오전 9시에 알려줘";
  const detect = vi.mocked(apiClient.post).mockResolvedValue({ status: "ordinary", recurrence: null });
  const input = screen.getByLabelText("CLI 입력");
  fireEvent.change(input, { target: { value: text } });
  const check = () => fireEvent.click(screen.getByRole("button", { name: "예약 제안 보기" }));
  check();
  await screen.findByText("예약 요청으로 해석하지 못했습니다.");
  expect(screen.queryByRole("region", { name: "대기 중" })).toBeNull();
  expect(input).toHaveValue(text);
  fireEvent.change(input, { target: { value: "새 입력" } });
  expect(screen.queryByText("예약 요청으로 해석하지 못했습니다.")).toBeNull();
  fireEvent.change(input, { target: { value: text } });
  expect(screen.queryByRole("button", { name: "대기열에 추가" })).toBeNull();
  check();
  fireEvent.click(await screen.findByRole("button", { name: "대기열에 추가" }));
  expect(input).toHaveValue("");
  expect(screen.getByRole("region", { name: "대기 중" })).toHaveTextContent(text);
  expect(detect).toHaveBeenCalledTimes(2);
  expect(posts).toBe(1);
  expect(replies).toHaveLength(0);
});

it("asks before interrupting a runner without live input and sends the chosen message after stopping", async () => {
  stopResult = "stopped";
  await send();
  queueMessage("순서상 먼저 대기");
  queueMessage("지금 보내려는 메시지");
  const row = screen.getByText("지금 보내려는 메시지").closest("li")!;
  const now = within(row).getByRole("button", { name: "지금 보내기" });
  now.focus();
  fireEvent.click(now);
  let dialog = await screen.findByRole("dialog", { name: "현재 실행을 중단하고 보낼까요?" });
  fireEvent.click(within(dialog).getByRole("button", { name: "대기 유지" }));
  await waitFor(() => expect(now).toHaveFocus());
  expect(posts).toBe(1);
  fireEvent.click(within(row).getByRole("button", { name: "지금 보내기" }));
  dialog = await screen.findByRole("dialog", { name: "현재 실행을 중단하고 보낼까요?" });
  fireEvent.click(within(dialog).getByRole("button", { name: "중단하고 보내기" }));
  await waitFor(() => expect(posts).toBe(2));
  expect(sent[1]?.text).toBe("지금 보내려는 메시지");
  expect(screen.getByText("순서상 먼저 대기")).toBeVisible();
});

it("requires explicit range confirmation for a long pending message", async () => {
  await send();
  const part = "가".repeat(12_000);
  const rest = "나".repeat(20);
  queueMessage(part + rest);
  await finishReply();
  expect(posts).toBe(1);
  fireEvent.click(screen.getByRole("button", { name: "지금 보내기" }));
  fireEvent.click(await screen.findByRole("button", { name: "이 범위를 Claude Code로 보내기" }));
  await waitFor(() => expect(posts).toBe(2));
  expect(sent[1]).toMatchObject({ text: part, selection: { id: "selected", fragment: 0 } });
  await finishReply();
  expect(posts).toBe(2);
  expect(screen.getByText(rest)).toBeVisible();
});

it("keeps an uncertain live input tied to the original attempt and does not start it as a new turn", async () => {
  liveInput = true;
  await send();
  queueMessage("전달 확인이 필요한 입력");
  const now = () => screen.getByRole("button", { name: "지금 보내기" });
  fireEvent.click(now());
  await waitFor(() => expect(replies).toHaveLength(1));
  followupResponse = Response.json({ error: { message: "추가 입력의 전달을 확인하지 못했습니다." } }, { status: 400 });
  await act(async () => acknowledge?.());
  expect(screen.getByRole("alert")).toHaveTextContent("전달을 확인하지 못했습니다");
  fireEvent.click(now());
  await waitFor(() => expect(replies).toHaveLength(2));
  expect(replies[1]).toEqual(replies[0]);
  followupResponse = Response.json({ error: { code: "CLI_FOLLOWUP_NOT_ACCEPTED", details: { available: false } } }, { status: 400 });
  await act(async () => acknowledge?.());
  await finishReply();
  expect(posts).toBe(1);
  expect(now()).toBeDisabled();
});

it("reconciles a live receipt after leaving and returning to the room", async () => {
  liveInput = true;
  const memory = createCliQueueMemory();
  const renderRoom = () => render(
    <QueryClientProvider client={new QueryClient()}>
      <CliThread initialRoom={room} createRoom={vi.fn()} queueMemory={memory} />
    </QueryClientProvider>,
  );
  const first = renderRoom();
  fireEvent.change(await screen.findByLabelText("CLI 입력"), { target: { value: "첫 요청" } });
  fireEvent.click(screen.getByRole("button", { name: "Claude Code로 보내기" }));
  await screen.findByText(/납품 예정일은/);
  queueMessage("늦게 수신을 확인한 입력");
  fireEvent.click(screen.getByRole("button", { name: "지금 보내기" }));
  await waitFor(() => expect(replies).toHaveLength(1));
  first.unmount();
  renderRoom();
  expect(await screen.findByText("늦게 수신을 확인한 입력")).toBeVisible();
  await act(async () => acknowledge?.());
  expect(screen.queryByText("늦게 수신을 확인한 입력")).toBeNull();
  expect(posts).toBe(1);
});

it("offers the confirmed interrupt path once a live runner reports that its input channel is full", async () => {
  liveInput = true;
  await send();
  queueMessage("현재 실행의 마지막 추가 입력");
  queueMessage("새 턴으로 보낼 입력");
  fireEvent.click(screen.getAllByRole("button", { name: "지금 보내기" })[0]!);
  await waitFor(() => expect(replies).toHaveLength(1));
  followupResponse = Response.json({ queued: true, preview: "가명 본문", available: false });
  await act(async () => acknowledge?.());
  fireEvent.click(screen.getByRole("button", { name: "지금 보내기" }));
  expect(await screen.findByRole("dialog", { name: "현재 실행을 중단하고 보낼까요?" })).toBeVisible();
  expect(replies).toHaveLength(1);
});

it("can retry a pending message after the live input channel finishes connecting", async () => {
  liveInput = true;
  connecting = true;
  await send();
  queueMessage("연결을 기다리는 메시지");
  const now = () => screen.getByRole("button", { name: "지금 보내기" });
  fireEvent.click(now());
  await waitFor(() => expect(replies).toHaveLength(1));
  followupResponse = Response.json({ error: { code: "CLI_FOLLOWUP_NOT_ACCEPTED", details: { available: false } } }, { status: 400 });
  await act(async () => acknowledge?.());
  await act(async () => chat?.enqueue(line({ type: "text", text: "납품 예정일은 " })));
  fireEvent.click(now());
  await waitFor(() => expect(replies).toHaveLength(2));
  expect(replies[1]?.attempt).not.toBe(replies[0]?.attempt);
  followupResponse = undefined;
  await act(async () => acknowledge?.());
  expect(screen.queryByRole("region", { name: "대기 중" })).toBeNull();
});

it.each(["done", "error"])("keeps a split draft editable while the first part settles (%s)", async (status) => {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <CliThread initialRoom={room} createRoom={vi.fn()} />
    </QueryClientProvider>,
  );
  const input = await screen.findByLabelText("CLI 입력");
  const fragment = "가".repeat(12000);
  const remainder = "나".repeat(20);
  fireEvent.change(input, { target: { value: fragment + remainder } });
  fireEvent.click(screen.getByRole("button", { name: "Claude Code로 보내기" }));
  const confirm = await screen.findByRole("button", { name: "이 범위를 Claude Code로 보내기" });
  fireEvent.click(screen.getByRole("button", { name: "원문" }));
  expect(screen.getByRole("region", { name: "원문" }).textContent).toBe(fragment);
  expect(posts).toBe(0);
  fireEvent.click(confirm);
  await waitFor(() => expect(input).toHaveValue(remainder));
  const edited = remainder + "\n다음 문장";
  fireEvent.change(input, { target: { value: edited } });
  await act(async () => {
    chat?.enqueue(line({ type: status, text: status === "error" ? "합성 전송 실패" : "", run }));
    chat?.close();
  });
  expect(input).toHaveValue(edited);
  if (status === "error") {
    fireEvent.click(await screen.findByRole("button", { name: "초안으로 돌아가기" }));
    expect(input).toHaveValue(fragment + "\n" + edited);
    expect(screen.queryByRole("button", { name: "초안으로 돌아가기" })).toBeNull();
  }
});

afterEach(() => {
  fetchSpy.mockRestore();
  useCliRunGuardStore.setState({ busy: false, pending: null });
});

async function openRecentContext(turns: number) {
  const settings = await screen.findByRole("button", { name: /실행기 설정 .+최근 대화 포함/ });
  await waitFor(() => expect(settings).toBeEnabled());
  fireEvent.click(settings);
  const option = await screen.findByRole("checkbox", { name: `최근 대화 최대 ${turns}턴 포함` });
  return { settings, option };
}

async function send(toolbar?: HTMLElement) {
  const { container } = render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <CliThread initialRoom={room} createRoom={vi.fn()} roomTitle="납품 공지 확인" toolbar={toolbar}>
          {null}
        </CliThread>
      </TooltipProvider>
    </QueryClientProvider>,
  );
  if (toolbar) container.prepend(toolbar);
  const input = await screen.findByLabelText("CLI 입력");
  fireEvent.change(input, { target: { value: "공지 일정을 정리해 줘" } });
  fireEvent.click(await screen.findByRole("button", { name: "Claude Code로 보내기" }));
  return screen.findByRole("button", { name: "Claude Code 세션 보기" });
}

it("protects a file inline in a new room without sending or clearing the chat draft", async () => {
  const createRoom = vi.fn(async () => room);
  vi.mocked(apiClient.post).mockResolvedValueOnce({
    operation: "mask", filename: "가명-사본.txt", changed: 1, unresolved: 0, data: btoa("masked"),
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <CliThread initialRoom={null} createRoom={createRoom} />
    </QueryClientProvider>,
  );
  const input = screen.getByLabelText("CLI 입력");
  fireEvent.change(input, { target: { value: "작성 중인 초안" } });
  const protection = screen.getByRole("button", { name: "파일 보호" });
  fireEvent.click(protection);
  const panel = within(screen.getByRole("region", { name: "파일 가명 사본과 복원" }));
  fireEvent.change(panel.getByLabelText("원본 또는 돌아온 사본"), {
    target: { files: [new File(["sample"], "original.txt", { type: "text/plain" })] },
  });
  expect(createRoom).not.toHaveBeenCalled();
  fireEvent.click(panel.getByRole("button", { name: "가명 사본 만들기" }));
  expect(await panel.findByRole("button", { name: "가명 사본 저장" })).toBeVisible();
  expect(createRoom).toHaveBeenCalledOnce();
  expect(apiClient.post).toHaveBeenCalledWith(`/workbench/conversations/${room}/file-pseudonyms`, {
    operation: "mask", format: "txt", data: btoa("sample"),
  });
  expect(input).toHaveValue("작성 중인 초안");
  expect(posts).toBe(0);
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("switches between the exact runner input and the original without resending", async () => {
  const toolbar = document.createElement("div");
  await send(toolbar);
  const trigger = within(toolbar).getByRole("button", { name: "전송 내용 확인" });
  fireEvent.click(trigger);
  const comparison = within(await screen.findByRole("complementary", { name: "전송 내용" }));
  expect(comparison.getByRole("region", { name: "가명 전송값" }).textContent).toBe(preparedInput);
  fireEvent.click(comparison.getByRole("button", { name: "원문" }));
  expect(comparison.getByRole("region", { name: "원문" }).textContent).toBe("공지 일정을 정리해 줘");
  expect(comparison.queryByText(preparedInput)).toBeNull();
  fireEvent.keyDown(comparison.getByRole("button", { name: /^원문$/ }), { key: "Escape" });
  await waitFor(() => expect(trigger).toHaveFocus());
  fireEvent.click(trigger);
  expect(await screen.findByRole("button", { name: "가명 전송값" })).toHaveAttribute("aria-pressed", "true");
  expect(posts).toBe(1);
  expect(views).toHaveLength(0);
});

it("opens, closes and reopens the same attempt's output without sending again", async () => {
  const opener = await send();
  expect(screen.getByText("실행 중")).toBeInTheDocument();
  fireEvent.click(opener);
  const dialog = await screen.findByRole("complementary", { name: "Claude Code 터미널 출력" });
  await waitFor(() => expect(dialog).toHaveTextContent("[P1#ab] 확인"));
  expect(dialog).toHaveTextContent("납품 공지 확인 · 읽기 전용");
  fireEvent.click(screen.getByRole("button", { name: "터미널 출력 닫기" }));
  await waitFor(() => expect(screen.queryByRole("complementary")).toBeNull());
  await waitFor(() => expect(opener).toHaveFocus());
  fireEvent.click(opener);
  await screen.findByRole("complementary", { name: "Claude Code 터미널 출력" });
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
    await screen.findByText("이 채팅을 나가면 실행 연결이 종료됩니다."),
  ).toBeVisible();
  expect(screen.getByRole("dialog", { name: "실행을 중단하고 이동" })).toBeVisible();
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
  const { settings, option } = await openRecentContext(1);
  fireEvent.click(option);
  fireEvent.click(settings);
  fireEvent.change(input, { target: { value: "로그인 확인용 초안" } });
  fireEvent.click(await screen.findByRole("button", { name: "Claude Code로 보내기" }));
  expect(await screen.findByText(/claude auth login/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "실행 환경 점검" })).toBeInTheDocument();
  await waitFor(() => expect(screen.getByLabelText("CLI 입력")).toHaveValue("로그인 확인용 초안"));
  expect(settings).not.toHaveTextContent("최근 대화 포함");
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
  const runCard = await screen.findByRole("group", { name: "요청을 보내는 중" });
  expect(runCard).toHaveAttribute("data-status-widget", "run");
  expect(useCliRunGuardStore.getState().busy).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "실행 중지" }));
  expect(await screen.findByRole("group", { name: "중지 요청 후 결과를 확인하지 못했습니다" }))
    .toHaveTextContent(/마지막 확인/);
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
  expect((await openRecentContext(1)).option).toBeChecked();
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
  const { settings, option } = await openRecentContext(1);
  expect(settings).toHaveTextContent("Codex · Default (gpt-6.2-astra) · 높음");
  expect(option).toBeChecked();
  fireEvent.click(option);
  expect(settings).not.toHaveTextContent("최근 대화 포함");
  fireEvent.click(settings);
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
  expect((await openRecentContext(2)).option).toBeChecked();
});

it("follows the runner's current model and supported effort with a saved Default choice", async () => {
  vi.mocked(apiClient.get)
    .mockImplementationOnce(async () => ({
      ...doctor,
      runtimes: [{ ...doctor.runtimes[1], model: "next-model", legacy_model: "old-model", models: [
        { id: "next-model", label: "Next model", efforts: ["medium"], default_effort: "medium" },
        { id: "old-model", label: "Old model", efforts: ["high"], default_effort: "high" },
      ] }],
    }))
    .mockImplementationOnce(async () => ({ messages: [], preferences: { engine: "codex", model: "default", effort: "high" } }));
  render(<QueryClientProvider client={new QueryClient()}>
    <CliThread initialRoom={room} createRoom={vi.fn()}>{null}</CliThread>
  </QueryClientProvider>);
  const controls = await screen.findByRole("button", { name: /Codex · Default \(Next model\) · 보통/ });
  expect(controls).toBeEnabled();
  fireEvent.change(screen.getByLabelText("CLI 입력"), { target: { value: "새 기본 모델로 보낼 초안" } });
  fireEvent.click(screen.getByRole("button", { name: "Codex로 보내기" }));
  await waitFor(() => expect(sent[0]).toMatchObject({ engine: "codex", model: "next-model", effort: "medium" }));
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
  fireEvent.click(screen.getByRole("button", { name: /실행기 설정 Claude Code.* · 보통/ }));
  fireEvent.change(screen.getByRole("combobox", { name: "실행기" }), {
    target: { value: "codex" },
  });
  await waitFor(() =>
    expect(apiClient.put).toHaveBeenCalledWith(`/workbench/runtime/rooms/${room}/cli-preferences`, {
      engine: "codex",
      effort: "medium",
      model: "default",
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
  expect(screen.getByRole("button", { name: /^실행기 설정/ })).not.toHaveTextContent("최근 대화 포함");
  vi.mocked(apiClient.get).mockImplementationOnce(async () => ({
    messages: [
      { role: "user", content: "다른 창의 질문" },
      { role: "assistant", content: "다른 창에서 저장된 답변" },
    ],
  }));
  await act(async () => {
    await queryClient.invalidateQueries({ queryKey: ["cli-transcript"] });
  });
  const { settings, option } = await openRecentContext(1);
  expect(option).toBeChecked();
  fireEvent.click(settings);
  fireEvent.change(input, { target: { value: "이어서 질문" } });
  fireEvent.click(screen.getByRole("button", { name: "Claude Code로 보내기" }));
  await waitFor(() => expect(sent[0]).toMatchObject({ include_recent: true, recent_limit: 1 }));
});

it.each(["unchanged", "edited", "other room"])(
  "clears only the original room composer on a confirmed schedule (%s)",
  async (mode) => {
    const source = "매일 오전 9시에 알려줘";
    let finish!: () => void;
    const confirm = new Promise<void>((resolve) => {
      finish = resolve;
    });
    vi.mocked(apiClient.post).mockImplementation(async (path: string) => {
      if (path.endsWith("/schedule-detection"))
        return {
          status: "proposal",
          recurrence: { interval_minutes: 1440, timezone: "UTC", weekday: null, at_time: "09:00" },
        };
      if (path.endsWith("/proposals")) return { id: "proposal", next_due: "2027-01-01T09:00:00Z" };
      if (path.endsWith("/confirm")) return confirm;
      throw new Error(path);
    });
    const client = new QueryClient();
    const roomView = (id: string) => (
      <QueryClientProvider client={client}>
        <CliThread key={id} initialRoom={id} createRoom={vi.fn()}>
          {null}
        </CliThread>
      </QueryClientProvider>
    );
    const view = render(roomView(room));
    const initial = await screen.findByLabelText("CLI 입력");
    fireEvent.change(initial, { target: { value: source } });
    fireEvent.click(await screen.findByRole("button", { name: "예약 제안 보기" }));
    fireEvent.change(await screen.findByLabelText("예약 이름"), { target: { value: "아침" } });
    fireEvent.click(screen.getByRole("button", { name: "예약 미리보기" }));
    fireEvent.click(await screen.findByRole("button", { name: "예약 확정" }));
    expect(initial).toHaveValue(source);
    if (mode === "edited") fireEvent.change(initial, { target: { value: "새로운 초안" } });
    if (mode === "other room") {
      view.rerender(roomView(run));
      fireEvent.change(await screen.findByLabelText("CLI 입력"), { target: { value: source } });
    }
    await act(async () => {
      finish();
    });
    if (mode !== "other room") await screen.findByText("POOKA에 예약을 등록했습니다.");
    expect(screen.getByLabelText("CLI 입력")).toHaveValue(
      mode === "other room" ? source : mode === "edited" ? "새로운 초안" : "",
    );
    expect(posts).toBe(0);
  },
);

it("requires an explicit CLI button after a local schedule check is declined", async () => {
  const text = "매일 오전 9시에 알려줘";
  const check = vi
    .mocked(apiClient.post)
    .mockReset()
    .mockResolvedValue({ status: "ordinary", recurrence: null });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <CliThread initialRoom={room} createRoom={vi.fn()}>
        {null}
      </CliThread>
    </QueryClientProvider>,
  );
  const input = await screen.findByLabelText("CLI 입력");
  fireEvent.change(input, { target: { value: text } });
  fireEvent.click(await screen.findByRole("button", { name: "예약 제안 보기" }));
  expect(
    await screen.findByRole("button", { name: "Claude Code로 일반 메시지 보내기" }),
  ).toBeEnabled();
  expect(screen.getByText("예약 요청으로 해석하지 못했습니다.")).toBeVisible();
  expect(input).toHaveValue(text);
  fireEvent.submit(input.closest("form")!);
  expect(check).toHaveBeenCalledTimes(1);
  expect(posts).toBe(0);
  fireEvent.change(input, { target: { value: "다른 원문" } });
  fireEvent.change(input, { target: { value: text } });
  expect(screen.queryByRole("button", { name: "Claude Code로 일반 메시지 보내기" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "예약 제안 보기" }));
  fireEvent.click(await screen.findByRole("button", { name: "Claude Code로 일반 메시지 보내기" }));
  await waitFor(() => expect(posts).toBe(1));
  expect(check).toHaveBeenCalledTimes(2);
});

it.each(["edit away and back", "switch rooms"])(
  "ignores a late ordinary decision after the user chooses to %s",
  async (mode) => {
    const text = "매일 오전 9시에 알려줘";
    let finish!: (result: { status: "ordinary" }) => void;
    const response = new Promise<{ status: "ordinary" }>((resolve) => {
      finish = resolve;
    });
    const check = vi.mocked(apiClient.post).mockReset().mockReturnValue(response);
    const client = new QueryClient();
    const roomView = (id: string) => (
      <QueryClientProvider client={client}>
        <CliThread key={id} initialRoom={id} createRoom={vi.fn()}>
          {null}
        </CliThread>
      </QueryClientProvider>
    );
    const view = render(roomView(room));
    const input = await screen.findByLabelText("CLI 입력");
    fireEvent.change(input, { target: { value: text } });
    fireEvent.click(await screen.findByRole("button", { name: "예약 제안 보기" }));
    await waitFor(() => expect(check).toHaveBeenCalledTimes(1));
    if (mode === "switch rooms") view.rerender(roomView(run));
    else fireEvent.change(input, { target: { value: "다른 원문" } });
    fireEvent.change(await screen.findByLabelText("CLI 입력"), { target: { value: text } });
    await act(async () => {
      finish({ status: "ordinary" });
    });
    expect(screen.queryByText("예약 요청으로 해석하지 못했습니다.")).toBeNull();
    expect(screen.getByRole("button", { name: "예약 제안 보기" })).toBeEnabled();
    expect(posts).toBe(0);
  },
);

it("orders a live checklist between earlier CLI turns and the next send without including it in the CLI request", async () => {
  const history = [
    { role: "user", content: "날짜가 없는 질문" },
    { role: "assistant", content: "날짜가 없는 답변" },
    { role: "user", content: "이전에 저장한 질문", started_at: "2020-01-01T08:00:00Z" },
    { role: "assistant", content: "이전에 저장한 답변", started_at: "2020-01-01T08:00:00Z" },
  ];
  vi.mocked(apiClient.get)
    .mockImplementationOnce(async () => doctor)
    .mockImplementationOnce(async () => ({ messages: history }));
  const client = new QueryClient();
  const checklist = {
    id: "daily-post",
    role: "assistant" as const,
    origin: "local-schedule" as const,
    content: "출근 전 확인할 체크리스트",
    timestamp: new Date("2020-01-01T09:00:00Z"),
  };
  const thread = (saved: typeof checklist[]) => (
    <QueryClientProvider client={client}>
      <CliThread initialRoom={room} createRoom={vi.fn()} savedMessages={saved} />
    </QueryClientProvider>
  );
  const view = render(thread([]));
  const input = await screen.findByLabelText("CLI 입력");
  await screen.findByText("이전에 저장한 답변");
  view.rerender(thread([checklist]));
  await screen.findByText(checklist.content);
  fireEvent.change(input, { target: { value: "새 문장을 적어 줘" } });
  fireEvent.click(screen.getByRole("button", { name: "Claude Code로 보내기" }));
  await screen.findByText("납품 예정일은");
  const viewport = screen.getByRole("region", { name: "채팅 메시지" });
  const orderedText = [
    ...history.map((message) => message.content),
    checklist.content,
    "새 문장을 적어 줘",
    "납품 예정일은",
  ];
  const indices = orderedText.map((word) => viewport.textContent!.indexOf(word));
  expect(indices.every((index) => index >= 0)).toBe(true);
  expect(indices).toEqual([...indices].sort((a, b) => a - b));
  expect(screen.getAllByText(checklist.content)).toHaveLength(1);
  expect(sent).toHaveLength(1);
  expect(sent[0]).toMatchObject({ text: "새 문장을 적어 줘", include_recent: true });
  expect(JSON.stringify(sent[0])).not.toContain(checklist.content);
  await act(async () => {
    chat?.enqueue(line({ type: "done", text: "" }));
    chat?.close();
  });
});

function renderThread() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <CliThread initialRoom={room} createRoom={vi.fn()} roomTitle="납품 공지 확인">{null}</CliThread>
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

function textFile(name: string) {
  return new File(["fixture"], name, { type: "text/plain" });
}

it("sends pasted files as text blocks after the message and keeps them out of the draft", async () => {
  upload.mockImplementation(async (file: File) => ({
    id: file.name, filename: file.name, mime_type: "text/plain", size: file.size, file_type: "text",
    parsed_text: "A-102 납기 12/18",
  }));
  renderThread();
  const input = await screen.findByLabelText("CLI 입력");
  fireEvent.change(input, { target: { value: "공지 요약해 줘" } });
  fireEvent.paste(input, { clipboardData: { files: [textFile("공지.txt")] } });
  const chips = await screen.findByRole("list", { name: "보낼 첨부 1개" });
  await within(chips).findByText("14자");
  expect(input).toHaveValue("공지 요약해 줘");

  fireEvent.click(screen.getByRole("button", { name: "Claude Code로 보내기" }));
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]).toMatchObject({ text: '공지 요약해 줘\n\n<첨부 이름="공지.txt">\nA-102 납기 12/18\n</첨부>' });
  await waitFor(() => expect(screen.queryByRole("list", { name: "보낼 첨부 1개" })).toBeNull());
  const sentFiles = await screen.findByRole("list", { name: "첨부 파일 1개" });
  expect(within(sentFiles).getByText("공지.txt")).toBeInTheDocument();
});

it("accepts ten dropped files at a time and blocks sending a file without text", async () => {
  upload.mockReset();
  upload.mockImplementation(async (file: File) => ({
    id: file.name, filename: file.name, mime_type: "text/plain", size: file.size, file_type: "text",
    parsed_text: file.name === "scan.png" ? null : "본문",
  }));
  renderThread();
  const input = await screen.findByLabelText("CLI 입력");
  const form = input.closest("form")!;
  const files = Array.from({ length: 11 }, (_, index) => textFile(`자료-${index + 1}.txt`));
  fireEvent.drop(form, { dataTransfer: { files, types: ["Files"] } });
  expect(await screen.findByRole("list", { name: "보낼 첨부 10개" })).toBeInTheDocument();
  expect(screen.getByText("한 번에 10개까지 첨부할 수 있습니다.")).toHaveAttribute("role", "status");
  expect(upload).toHaveBeenCalledTimes(10);

  fireEvent.click(screen.getByRole("button", { name: "자료-10.txt 첨부 빼기" }));
  fireEvent.paste(input, { clipboardData: { files: [new File(["png"], "scan.png", { type: "image/png" })] } });
  expect(await screen.findByText("이 파일에서 보낼 수 있는 텍스트를 찾지 못했습니다.")).toBeInTheDocument();
  fireEvent.change(input, { target: { value: "확인" } });
  expect(screen.getByRole("button", { name: "Claude Code로 보내기" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "scan.png 첨부 빼기" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "Claude Code로 보내기" })).toBeEnabled());
  expect(sent).toHaveLength(0);
});


it("reads a page in the user's browser, reads it again after sign-in, and sends its text", async () => {
  const gmail = "https://mail.google.com/mail/u/0/?tab=rm&ogbl#inbox";
  const reads: unknown[] = [];
  vi.mocked(apiClient.post).mockImplementation(async (path: string, body?: unknown) => {
    if (!path.endsWith("/web-sources")) return {};
    reads.push(body);
    return reads.length === 1
      ? { status: "WAITING_AUTH", url: gmail, browser: "ego-lite" }
      : { status: "COLLECTED", url: gmail, browser: "ego-lite", text: "참가 확정 · 12월 10일 POOKA 밋업", truncated: false };
  });
  renderThread();
  const input = await screen.findByLabelText("CLI 입력");
  fireEvent.change(input, { target: { value: `${gmail} 를 확인해서 참가하기로 한 행사를 알려줘` } });
  fireEvent.click(await screen.findByRole("button", { name: "mail.google.com/mail/u/0/ 페이지를 기기에서 읽어 첨부" }));

  expect(await screen.findByText("로그인 필요 · ego lite 창에서 로그인한 뒤 다시 읽으세요.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Claude Code로 보내기" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "다시 읽기" }));
  const chips = screen.getByRole("list", { name: "보낼 첨부 1개" });
  await within(chips).findByText("24자");
  expect(reads).toEqual([{ url: gmail }, { url: gmail }]);
  expect(screen.queryByRole("list", { name: "읽을 수 있는 웹 페이지" })).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Claude Code로 보내기" }));
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]).toMatchObject({
    text: `${gmail} 를 확인해서 참가하기로 한 행사를 알려줘\n\n<첨부 이름="웹 페이지 ${gmail}">\n참가 확정 · 12월 10일 POOKA 밋업\n</첨부>`,
  });
});

it("moves long attachments into the reviewed draft once, so a failed review never sends them twice", async () => {
  upload.mockReset();
  upload.mockImplementation(async (file: File) => ({
    id: file.name, filename: file.name, mime_type: "text/plain", size: file.size, file_type: "text",
    parsed_text: "가".repeat(12_100),
  }));
  renderThread();
  const input = await screen.findByLabelText("CLI 입력");
  fireEvent.change(input, { target: { value: "요약" } });
  fireEvent.paste(input, { clipboardData: { files: [textFile("긴 공지.txt")] } });
  await within(await screen.findByRole("list", { name: "보낼 첨부 1개" })).findByText("12,100자");
  fireEvent.click(screen.getByRole("button", { name: "Claude Code로 보내기" }));

  await waitFor(() => expect(screen.queryByRole("list", { name: "보낼 첨부 1개" })).toBeNull());
  expect((input as HTMLTextAreaElement).value.match(/<첨부 이름=/gu)).toHaveLength(1);
  expect((input as HTMLTextAreaElement).value.startsWith('요약\n\n<첨부 이름="긴 공지.txt">\n')).toBe(true);
  expect(sent).toHaveLength(0);
});


it("attaches files pasted or dropped anywhere on the screen, but not into another field", async () => {
  upload.mockReset();
  upload.mockImplementation(async (file: File) => ({
    id: file.name, filename: file.name, mime_type: "text/plain", size: file.size, file_type: "text", parsed_text: "본문",
  }));
  renderThread();
  const input = await screen.findByLabelText("CLI 입력");
  fireEvent.paste(document.body, { clipboardData: { files: [textFile("붙여넣기.txt")] } });
  expect(await screen.findByRole("list", { name: "보낼 첨부 1개" })).toBeInTheDocument();
  await waitFor(() => expect(input).toHaveFocus());

  fireEvent.drop(screen.getByRole("region", { name: "채팅 메시지" }),
    { dataTransfer: { files: [textFile("끌어오기.txt")], types: ["Files"] } });
  expect(await screen.findByRole("list", { name: "보낼 첨부 2개" })).toBeInTheDocument();

  const other = document.createElement("input");
  document.body.append(other);
  fireEvent.paste(other, { clipboardData: { files: [textFile("다른 칸.txt")] } });
  expect(screen.queryByText("다른 칸.txt")).toBeNull();
  other.remove();
});

it("asks before sending a page address without its content, and sends either way", async () => {
  const page = "https://example.com/notice";
  vi.mocked(apiClient.post).mockImplementation(async (path: string) => path.endsWith("/web-sources")
    ? { status: "COLLECTED", url: page, browser: "ego-lite", text: "공지 본문" } : {});
  renderThread();
  const input = await screen.findByLabelText("CLI 입력");
  fireEvent.change(input, { target: { value: `${page} 요약해 줘` } });
  fireEvent.click(screen.getByRole("button", { name: "Claude Code로 보내기" }));
  const ask = await screen.findByRole("group", { name: "웹 페이지 함께 보내기" });
  expect(sent).toHaveLength(0);

  fireEvent.click(within(ask).getByRole("button", { name: "읽고 보내기" }));
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]).toMatchObject({
    text: `${page} 요약해 줘\n\n<첨부 이름="웹 페이지 ${page}">\n공지 본문\n</첨부>`,
  });
});

it("sends only the address when the user declines the page read", async () => {
  renderThread();
  const input = await screen.findByLabelText("CLI 입력");
  fireEvent.change(input, { target: { value: "https://example.com/a 링크만 전달" } });
  fireEvent.click(screen.getByRole("button", { name: "Claude Code로 보내기" }));
  fireEvent.click(within(await screen.findByRole("group", { name: "웹 페이지 함께 보내기" }))
    .getByRole("button", { name: "주소만 보내기" }));
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]).toMatchObject({ text: "https://example.com/a 링크만 전달" });
});

it("asks before Claude Code reads a page and shows the masked text it sent", async () => {
  await send();
  act(() => chat!.enqueue(line({
    type: "page_request", request: { id: "page-1", url: "https://example.com/events", seconds: 60 },
  })));
  const card = await screen.findByRole("group", { name: "Claude Code가 이 페이지를 읽으려 합니다" });
  expect(within(card).getByText("https://example.com/events")).toBeVisible();
  expect(card).not.toContainElement(document.activeElement as HTMLElement);
  fireEvent.click(within(card).getByRole("button", { name: "읽기 허용" }));
  await waitFor(() => expect(pageDecisions).toEqual([{ request: "page-1", allow: true }]));
  await waitFor(() => expect(screen.queryByRole("group", { name: "Claude Code가 이 페이지를 읽으려 합니다" })).toBeNull());
  act(() => {
    chat!.enqueue(line({ type: "page_read", page: {
      id: "page-1", url: "https://example.com/events", status: "read", chars: 14, preview: "참가자 [P1#ab] 확정",
    } }));
    chat!.enqueue(line({ type: "text", text: "행사를 확인했습니다." }));
  });
  const read = await screen.findByRole("group", { name: "페이지 읽음 · 14자" });
  fireEvent.click(within(read).getByText("보낸 내용 보기"));
  expect(within(read).getByText("참가자 [P1#ab] 확정")).toBeVisible();
});

it("tells a runner without the page tool to paste the address instead", async () => {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <CliThread initialRoom={room} createRoom={vi.fn()} roomTitle="메일 확인">{null}</CliThread>
      </TooltipProvider>
    </QueryClientProvider>,
  );
  const input = await screen.findByLabelText("CLI 입력");
  const hint = "이 실행기는 브라우저를 직접 열 수 없습니다. 주소를 붙여 넣으면 이 기기에서 읽어 첨부합니다.";
  fireEvent.change(input, { target: { value: "ego browser로 오늘 메일 확인해줘" } });
  expect(await screen.findByText(hint)).toBeVisible();
  fireEvent.change(input, { target: { value: "ego browser로 https://mail.example.com 확인해줘" } });
  await waitFor(() => expect(screen.queryByText(hint)).toBeNull());
});

const replyUsage = {
  engine: "anthropic",
  model: "claude-opus-5-5",
  input_tokens: 1234,
  output_tokens: 56,
  total_tokens: 1290,
  cache_read_tokens: 1000,
  cache_write_tokens: 0,
};

it("shows the saved token usage under an API runner reply and none under a CLI reply", async () => {
  vi.mocked(apiClient.get)
    .mockImplementationOnce(async () => doctor)
    .mockImplementationOnce(async () => ({
      messages: [
        { role: "user", content: "CLI 질문" },
        { role: "assistant", content: "CLI 답변" },
        { role: "user", content: "API 질문" },
        { role: "assistant", content: "API 답변", usage: replyUsage },
      ],
    }));
  renderThread();
  const usage = await screen.findByTestId("reply-token-usage");
  expect(usage).toHaveTextContent("입력 1,234 · 출력 56 토큰 · 캐시 1,000");
  expect(usage).toHaveAttribute("title", "claude-opus-5-5 · 합계 1,290 토큰");
  expect(screen.getAllByTestId("reply-token-usage")).toHaveLength(1);
  expect(usage.parentElement).toHaveTextContent("API 답변");
});

it("shows a new reply's token usage once the server saved it", async () => {
  await send();
  expect(screen.queryByTestId("reply-token-usage")).toBeNull();
  await act(async () => {
    chat?.enqueue(line({ type: "saving", text: "" }));
    chat?.enqueue(line({ type: "done", text: "", usage: { ...replyUsage, cache_read_tokens: 0 } }));
    chat?.close();
  });
  const usage = await screen.findByTestId("reply-token-usage");
  expect(usage).toHaveTextContent("입력 1,234 · 출력 56 토큰");
  expect(usage).not.toHaveTextContent("캐시");
  expect(usage.parentElement).toHaveTextContent("납품 예정일은");
});

it("sends allow_schedule_text=true and breaks URL confirmation loops on user ordinary-send bypass", async () => {
  const message = "매일 오전 9시에 https://example.com 요약해줘";
  const post = vi.mocked(apiClient.post).mockImplementation(async (path: string) => {
    if (path.endsWith("/schedule-detection")) {
      return {
        status: "proposal",
        recurrence: { interval_minutes: 1440, timezone: "Asia/Seoul", at_time: "09:00", weekday: null },
      };
    }
    if (path.endsWith("/schedule-draft-context")) {
      return { suggested_prompt: "", prompt_from_previous_turn: false, previous_turn_available: false, sources: [], runners: [] };
    }
    return {};
  });
  renderThread();
  const input = await screen.findByLabelText("CLI 입력");
  fireEvent.change(input, { target: { value: message } });
  fireEvent.click(await screen.findByRole("button", { name: "예약 제안 보기" }));
  const bypass = await screen.findByRole("button", { name: "예약이 아니라 지금 바로 질문 보내기" });
  fireEvent.click(bypass);

  // User bypass must not show the misleading "could not interpret as schedule" notice.
  expect(screen.queryByText("예약 요청으로 해석하지 못했습니다.")).toBeNull();
  const sendAddressOnly = await screen.findByRole("button", { name: "주소만 보내기" });
  fireEvent.click(sendAddressOnly);

  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]).toMatchObject({
    text: message,
    allow_schedule_text: true,
  });
  // Must NOT re-trigger schedule-detection a second time.
  const detectionCalls = post.mock.calls.filter(([p]) => p.endsWith("/schedule-detection"));
  expect(detectionCalls).toHaveLength(1);
});

it("keeps schedule composer parity around the 32,000-character draft ceiling", async () => {
  renderThread();
  const input = await screen.findByLabelText("CLI 입력");
  fireEvent.change(input, { target: { value: "매일 오전 9시에 " + "가".repeat(12000) + " 정리해줘" } });
  expect(screen.getByRole("button", { name: "예약 제안 보기" })).toBeEnabled();
  fireEvent.change(input, { target: { value: "매일 오전 9시에 " + "가".repeat(32001) + " 정리해줘" } });
  expect(screen.queryByRole("button", { name: "예약 제안 보기" })).toBeNull();
  expect(screen.getByRole("button", { name: "Claude Code로 보내기" })).toBeEnabled();
});

it("does not submit edited text when clicking bypass on a stale schedule proposal", async () => {
  vi.mocked(apiClient.post).mockImplementation(async (path: string) => {
    if (path.endsWith("/schedule-detection")) {
      return {
        status: "proposal",
        recurrence: { interval_minutes: 1440, timezone: "Asia/Seoul", at_time: "09:00", weekday: null },
      };
    }
    if (path.endsWith("/schedule-draft-context")) {
      return { suggested_prompt: "", prompt_from_previous_turn: false, previous_turn_available: false, sources: [], runners: [] };
    }
    return {};
  });
  renderThread();
  const input = await screen.findByLabelText("CLI 입력");
  fireEvent.change(input, { target: { value: "매일 오전 9시에 보고서 정리해줘" } });
  fireEvent.click(await screen.findByRole("button", { name: "예약 제안 보기" }));
  const bypass = await screen.findByRole("button", { name: "예약이 아니라 지금 바로 질문 보내기" });
  // Edit composer to a different draft before clicking bypass on the open draft.
  fireEvent.change(input, { target: { value: "매일 오전 10시에 https://example.com 요약해줘" } });
  fireEvent.click(bypass);
  await waitFor(() => expect(screen.queryByRole("region", { name: "예약 제안" })).toBeNull());
  expect(sent).toHaveLength(0);
});

const discoveredSkill = {
  slug: "disc-skill-alpha", kind: "skill", name: "Alpha", description: "", source: "discovered",
  enabled: false, status: "available", toggle_readonly: false, can_delete: false, trusted: false,
  env_keys: [], tool_names: [], children: [],
};
const failedPlugin = { ...discoveredSkill, slug: "disc-plugin-gone", kind: "plugin", name: "Gone",
  failure_reason: "folder_missing" };

function withCatalog(discovered: object[]) {
  vi.mocked(apiClient.get).mockImplementation(async (path: string) =>
    path.includes("doctor") ? doctor
      : path === "/workbench/extensions"
        ? { default_permission_level: 3, discovered, enabled: [], disabled: [], runners: [],
            enabled_top_level_count: 0 }
        : { messages: [] });
}

function newChat(createRoom = vi.fn(async () => room)) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <TooltipProvider>
        <CliThread initialRoom={null} createRoom={createRoom}>{null}</CliThread>
      </TooltipProvider>
    </QueryClientProvider>,
  );
}

const dismissCalls = () =>
  vi.mocked(apiClient.post).mock.calls.filter(([path]) => path === "/workbench/extensions/discovery/dismiss");

it("keeps the discovery countdown running while the empty composer only has focus", async () => {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
  try {
    withCatalog([discoveredSkill, failedPlugin]);
    vi.mocked(apiClient.post).mockResolvedValue({ dismissed: 0 });
    newChat();
    expect(await screen.findByText("10초 후 모두 연동합니다")).toBeVisible();
    expect(screen.getByText("내 CLI에서 스킬 1개를 찾았습니다")).toBeVisible();
    const input = screen.getByLabelText("CLI 입력");
    act(() => input.focus());
    act(() => vi.advanceTimersByTime(3000));
    expect(screen.getByText("7초 후 모두 연동합니다")).toBeVisible();
    fireEvent.change(input, { target: { value: "작성 중" } });
    act(() => vi.advanceTimersByTime(3000));
    expect(screen.getByText("7초 후 모두 연동합니다")).toBeVisible();
  } finally {
    vi.useRealTimers();
    vi.mocked(apiClient.get).mockImplementation(async (path: string) =>
      path.includes("doctor") ? doctor : { messages: [] });
  }
});

it("defers only the shown, enable-able discovered items when the user sends", async () => {
  try {
    withCatalog([discoveredSkill, failedPlugin]);
    vi.mocked(apiClient.post).mockResolvedValue({ dismissed: 1 });
    newChat();
    expect(await screen.findByText("내 CLI에서 스킬 1개를 찾았습니다")).toBeVisible();
    fireEvent.change(screen.getByLabelText("CLI 입력"), { target: { value: "보낼 메시지" } });
    fireEvent.click(await screen.findByRole("button", { name: "Claude Code로 보내기" }));
    await waitFor(() => expect(dismissCalls()).toHaveLength(1));
    expect(dismissCalls()[0]![1]).toEqual({ slugs: ["disc-skill-alpha"] });
  } finally {
    vi.mocked(apiClient.get).mockImplementation(async (path: string) =>
      path.includes("doctor") ? doctor : { messages: [] });
  }
});

it("defers nothing when the discovery card was never shown", async () => {
  try {
    withCatalog([failedPlugin]);
    vi.mocked(apiClient.post).mockResolvedValue({ dismissed: 0 });
    newChat();
    const input = await screen.findByLabelText("CLI 입력");
    await waitFor(() => expect(apiClient.get).toHaveBeenCalledWith("/workbench/extensions", expect.anything()));
    expect(screen.queryByText(/초 후 모두 연동합니다/)).toBeNull();
    fireEvent.change(input, { target: { value: "보낼 메시지" } });
    fireEvent.click(await screen.findByRole("button", { name: "Claude Code로 보내기" }));
    await waitFor(() => expect(posts).toBe(1));
    expect(dismissCalls()).toHaveLength(0);
  } finally {
    vi.mocked(apiClient.get).mockImplementation(async (path: string) =>
      path.includes("doctor") ? doctor : { messages: [] });
  }
});
