import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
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
  ],
  priorities: { chat: ["claude"], document: [], web: [] },
};

vi.mock("@/lib/api-client", () => ({
  apiClient: {
    get: vi.fn(async (path: string) => (path.includes("doctor") ? doctor : { messages: [] })),
  },
}));

const encoder = new TextEncoder();
const line = (value: object) => encoder.encode(JSON.stringify(value) + "\n");
let chat: ReadableStreamDefaultController<Uint8Array> | null;
let posts: number;
let views: string[];
let fetchSpy: { mockRestore: () => void };

beforeEach(() => {
  chat = null;
  posts = 0;
  views = [];
  fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    if (url.endsWith("/cli-chat") && init?.method === "POST") {
      posts += 1;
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
  fireEvent.click(screen.getByLabelText("이번 입력의 외부 CLI 전송을 허용합니다."));
  fireEvent.click(screen.getByRole("button", { name: "CLI에 보내기" }));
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
  render(
    <QueryClientProvider client={new QueryClient()}>
      <CliThread initialRoom={room} createRoom={vi.fn()} roomTitle="납품 공지 확인">
        {null}
      </CliThread>
    </QueryClientProvider>,
  );
  const input = await screen.findByLabelText("CLI 입력");
  fireEvent.change(input, { target: { value: "로그인 확인용 초안" } });
  fireEvent.click(screen.getByLabelText("이번 입력의 외부 CLI 전송을 허용합니다."));
  fireEvent.click(screen.getByRole("button", { name: "CLI에 보내기" }));
  expect(await screen.findByText(/claude auth login/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "실행 환경 점검" })).toBeInTheDocument();
  await waitFor(() => expect(screen.getByLabelText("CLI 입력")).toHaveValue("로그인 확인용 초안"));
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
  fireEvent.click(screen.getByLabelText("이번 입력의 외부 CLI 전송을 허용합니다."));
  fireEvent.click(screen.getByRole("button", { name: "CLI에 보내기" }));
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
  fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    expect(String(input)).toContain(`/cli-runs/${run}/events?after=`);
    return new Response(
      [
        { type: "hello", engine: "claude", phase: "saving", first: 1, last: 5 },
        { type: "end", phase: "saved" },
      ]
        .map((item) => JSON.stringify(item))
        .join("\n") + "\n",
    );
  });
  fireEvent.click(screen.getByRole("button", { name: "실행 중지" }));
  await screen.findByText("답변 저장 완료");
  expect(useCliRunGuardStore.getState().busy).toBe(false);
});
