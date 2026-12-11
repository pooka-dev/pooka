import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ArtifactFrame } from "./artifact-frame";

const halt = vi.fn(() => Promise.resolve(true));

beforeEach(() => {
  vi.useFakeTimers();
  (window as unknown as { agentKitDesktop?: object }).agentKitDesktop = { haltArtifactFrame: halt };
});
afterEach(() => {
  vi.useRealTimers();
  halt.mockClear();
  delete (window as unknown as { agentKitDesktop?: object }).agentKitDesktop;
});

function frameOf(container: HTMLElement) {
  const frame = container.querySelector("iframe");
  if (!frame) throw new Error("no frame");
  return frame;
}

function send(source: MessageEventSource | null, data: unknown) {
  act(() => {
    window.dispatchEvent(new MessageEvent("message", { data, source }));
  });
}

it("runs scripts in a frame without same-origin access", () => {
  const { container } = render(<ArtifactFrame document="<p>x</p>" title="표" />);
  const frame = frameOf(container);
  expect(frame.getAttribute("sandbox")).toBe("allow-scripts");
  expect(frame.getAttribute("name")).toMatch(/^pooka-artifact-[0-9a-f-]{36}$/);
  expect(screen.getByRole("status")).toHaveTextContent("결과물을 준비하는 중…");
});

it("reads signals only from its own frame", () => {
  const { container } = render(<ArtifactFrame document="<p>x</p>" title="표" />);
  send(window, { type: "pooka-error", message: "spoofed" });
  expect(screen.queryByRole("alert")).toBeNull();
  send(frameOf(container).contentWindow, { type: "pooka-ready" });
  expect(screen.queryByRole("status")).toBeNull();
  send(frameOf(container).contentWindow, { type: "pooka-error", message: "x is undefined\n at y" });
  expect(screen.getByRole("alert")).toHaveTextContent("결과물 실행 중 오류: x is undefined");
});

it("halts a frame that stops answering and can run it again", () => {
  const { container } = render(<ArtifactFrame document="<p>x</p>" title="표" />);
  const first = frameOf(container).getAttribute("name");
  act(() => {
    vi.advanceTimersByTime(6100);
  });
  expect(screen.getByRole("alert")).toHaveTextContent("결과물이 응답하지 않아 멈췄습니다");
  expect(container.querySelector("iframe")).toBeNull();
  expect(halt).toHaveBeenCalledWith(first);
  fireEvent.click(screen.getByRole("button", { name: /다시 실행/ }));
  expect(frameOf(container).getAttribute("name")).not.toBe(first);
});

it("keeps running while the frame answers", () => {
  const { container } = render(<ArtifactFrame document="<p>x</p>" title="표" />);
  for (let i = 0; i < 8; i += 1) {
    act(() => {
      vi.advanceTimersByTime(1000);
    });
    send(frameOf(container).contentWindow, { type: "pooka-pong", id: i });
  }
  expect(container.querySelector("iframe")).not.toBeNull();
  expect(halt).not.toHaveBeenCalled();
});
