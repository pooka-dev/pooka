import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { useRef } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { initialSession, type SessionState } from "@/lib/cli-session";
import { CliSessionView, useSessionFeed, type PanelMemory } from "./cli-session-panel";
import { SessionDockContext } from "./session-dock";

const target = { room: "room-1", run: "run-1", engine: "Claude Code" };

function state(change: Partial<SessionState> = {}): SessionState {
  return {
    ...initialSession("Claude Code"),
    observer: "live",
    phase: "running",
    last: 3,
    rows: [
      {
        kind: "event",
        seq: 1,
        at: "2026-11-26T05:32:07Z",
        source: "pooka",
        text: "실행기 연결 확인",
      },
      {
        kind: "event",
        seq: 2,
        at: "2026-11-26T05:32:08Z",
        source: "cli",
        text: "<b>굵게</b> 아님",
      },
    ],
    ...change,
  };
}

function Panel(props: { value: SessionState; chatActive?: boolean; onClose?: () => void }) {
  const memory = useRef<PanelMemory>({ top: 0, follow: true, focus: null });
  return (
    <CliSessionView
      target={target}
      roomTitle="납품 공지 확인"
      state={props.value}
      error={null}
      chatActive={props.chatActive ?? true}
      onReconnect={vi.fn()}
      onClose={props.onClose ?? vi.fn()}
      memory={memory}
    />
  );
}

let fetchSpy: { mockRestore: () => void } | null = null;
afterEach(() => {
  fetchSpy?.mockRestore();
  fetchSpy = null;
});

it("opens a titled read-only modal on narrow rooms and renders output as plain text", async () => {
  const onClose = vi.fn();
  render(<Panel value={state()} onClose={onClose} />);
  const dialog = await screen.findByRole("dialog", { name: "Claude Code 터미널 출력" });
  expect(dialog).toHaveTextContent("납품 공지 확인 · 읽기 전용");
  expect(dialog).toHaveTextContent("<b>굵게</b> 아님");
  expect(dialog.querySelector("b")).toBeNull();
  expect(dialog).toHaveTextContent("POOKA 상태");
  expect(dialog).toHaveTextContent("CLI 출력");
  expect(dialog).toHaveTextContent("중지하려면 닫고 채팅에서 ‘실행 중지’를 누르세요.");
  expect(screen.getByRole("button", { name: "터미널 출력 닫기" })).toHaveFocus();
  fireEvent.keyDown(dialog, { key: "Escape" });
  expect(onClose).toHaveBeenCalled();
});

it("docks beside the chat when both fit and closes on Escape from inside", () => {
  const node = document.createElement("div");
  document.body.append(node);
  const onClose = vi.fn();
  render(
    <SessionDockContext.Provider value={{ node, wide: true }}>
      <Panel value={state()} onClose={onClose} />
    </SessionDockContext.Provider>,
  );
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(node).toHaveTextContent("Claude Code 터미널 출력");
  expect(node).not.toHaveTextContent("중지하려면 닫고");
  fireEvent.keyDown(screen.getByRole("button", { name: "터미널 출력 닫기" }), { key: "Escape" });
  expect(onClose).toHaveBeenCalled();
  node.remove();
});

it("separates a lost viewer connection from the run and offers to reconnect", async () => {
  render(<Panel value={state({ observer: "disconnected" })} />);
  const dialog = await screen.findByRole("dialog");
  expect(dialog).toHaveTextContent("출력 연결이 끊겼습니다 · 마지막 확인한 출력");
  expect(dialog).toHaveTextContent("채팅에서는 계속 실행 중입니다.");
  expect(screen.getByRole("button", { name: "이 실행의 출력 다시 연결" })).toBeInTheDocument();
});

it("shows CLI completion apart from a failed save and marks missed output", async () => {
  render(
    <Panel
      value={state({
        phase: "save_failed",
        observer: "ended",
        missed: true,
        rows: [{ kind: "gap", from: 4, to: 6, initial: false }],
      })}
      chatActive={false}
    />,
  );
  const dialog = await screen.findByRole("dialog");
  expect(dialog).toHaveTextContent("CLI 응답 완료 · 답변을 저장하지 못했습니다");
  expect(dialog).toHaveTextContent("채팅 답변을 저장하지 못했습니다.");
  expect(dialog).toHaveTextContent("중간 출력 일부를 받지 못했습니다.");
  expect(dialog).toHaveTextContent("받지 못한 출력 3개를 건너뛰었습니다.");
  expect(screen.queryByRole("button", { name: "이 실행의 출력 다시 연결" })).toBeNull();
});

function ndjson(lines: object[]) {
  return new Response(lines.map((line) => JSON.stringify(line)).join("\n") + "\n", {
    headers: { "Content-Type": "application/x-ndjson" },
  });
}

it("subscribes only while open and reconnects after the last rendered sequence", async () => {
  const calls: string[] = [];
  fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    calls.push(String(input));
    if (calls.length === 1)
      return ndjson([
        { type: "hello", engine: "Claude Code", phase: "running", first: 1, last: 2 },
        { type: "event", seq: 1, at: "t", source: "pooka", text: "a", phase: "running" },
        { type: "event", seq: 2, at: "t", source: "cli", text: "b", phase: "running" },
      ]);
    return ndjson([
      { type: "hello", engine: "Claude Code", phase: "saved", first: 1, last: 4 },
      { type: "event", seq: 3, at: "t", source: "cli", text: "c", phase: "running" },
      { type: "event", seq: 4, at: "t", source: "pooka", text: "d", phase: "saved" },
      { type: "end", phase: "saved" },
    ]);
  });
  const { result, rerender } = renderHook(({ open }) => useSessionFeed(target, open), {
    initialProps: { open: false },
  });
  expect(calls).toEqual([]);
  rerender({ open: true });
  await waitFor(() => expect(result.current.state.observer).toBe("disconnected"));
  expect(result.current.state.last).toBe(2);
  act(() => result.current.reconnect());
  await waitFor(() => expect(result.current.state.observer).toBe("ended"));
  expect(calls[1]).toContain("after=2");
  expect(result.current.state.rows.map((row) => (row.kind === "event" ? row.text : ""))).toEqual([
    "a",
    "b",
    "c",
    "d",
  ]);
  rerender({ open: false });
  await waitFor(() => expect(result.current.state.rows).toHaveLength(0));
  expect(calls).toHaveLength(2);
});
