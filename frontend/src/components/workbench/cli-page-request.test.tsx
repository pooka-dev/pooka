import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CliPageReads, CliPageRequest } from "./cli-page-request";

afterEach(() => vi.restoreAllMocks());

const endpoint = "/api/workbench/runtime/rooms/r/cli-runs/u/page-requests";

function show(browsers: ("ego-lite" | "chrome")[], onDecided = vi.fn(), browser: "ego-lite" | "chrome" = "ego-lite") {
  const { getByRole, rerender } = render(<textarea aria-label="작성란" />);
  getByRole("textbox", { name: "작성란" }).focus();
  rerender(
    <>
      <textarea aria-label="작성란" />
      <CliPageRequest
        request={{ id: "p1", url: "https://example.com/events", seconds: 60, browser, browsers }}
        runner="Codex" endpoint={endpoint} disabled={false} onDecided={onDecided} />
    </>,
  );
  return onDecided;
}

it("names the runner, keeps focus in the composer and reads in the browser the user picks", async () => {
  const post = vi.spyOn(globalThis, "fetch").mockResolvedValue(
    new Response(JSON.stringify({ decided: true }), { status: 200 }),
  );
  const decided = show(["ego-lite", "chrome"]);

  expect(screen.getByText("Codex가 이 페이지를 읽으려 합니다")).toBeVisible();
  expect(screen.getByRole("textbox", { name: "작성란" })).toHaveFocus();
  fireEvent.change(screen.getByRole("combobox", { name: "읽을 브라우저" }), { target: { value: "chrome" } });
  fireEvent.click(screen.getByRole("button", { name: "읽기 허용" }));

  await waitFor(() => expect(decided).toHaveBeenCalled());
  const [, init] = post.mock.calls[0]!;
  expect(post.mock.calls[0]![0]).toBe(endpoint);
  expect(JSON.parse(String(init?.body))).toEqual({ request: "p1", allow: true, browser: "chrome" });
});

it("shows the one installed browser without a choice and sends no browser on refusal", async () => {
  const post = vi.spyOn(globalThis, "fetch").mockResolvedValue(
    new Response(JSON.stringify({ decided: true }), { status: 200 }),
  );
  show(["ego-lite"]);

  expect(screen.queryByRole("combobox")).toBeNull();
  expect(screen.getByText("ego lite · 한 번만 읽기")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "거부" }));

  await waitFor(() => expect(post).toHaveBeenCalled());
  expect(JSON.parse(String(post.mock.calls[0]![1]?.body))).toEqual({ request: "p1", allow: false });
});

it("starts from an installed browser when the setting's browser is gone", async () => {
  const post = vi.spyOn(globalThis, "fetch").mockResolvedValue(
    new Response(JSON.stringify({ decided: true }), { status: 200 }),
  );
  show(["ego-lite"], vi.fn(), "chrome");

  expect(screen.getByText("ego lite · 한 번만 읽기")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "읽기 허용" }));
  await waitFor(() => expect(post).toHaveBeenCalled());
  expect(JSON.parse(String(post.mock.calls[0]![1]?.body)).browser).toBe("ego-lite");
});

it("closes itself when the approval time runs out", () => {
  vi.useFakeTimers();
  try {
    const decided = show(["ego-lite", "chrome"]);
    vi.advanceTimersByTime(59_000);
    expect(decided).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1_000);
    expect(decided).toHaveBeenCalledOnce();
  } finally {
    vi.useRealTimers();
  }
});

it("lets the user finish signing in and read the page again, or continue without it", async () => {
  const post = vi.spyOn(globalThis, "fetch").mockResolvedValue(
    new Response(JSON.stringify({ decided: true }), { status: 200 }),
  );
  const login = "/api/workbench/runtime/rooms/r/cli-runs/u/page-logins";
  render(<CliPageReads loginEndpoint={login} pages={[{
    id: "p1", url: "https://example.com/members", status: "login", waiting: true, seconds: 180,
    browser: "chrome", need: "login",
  }]} />);

  expect(screen.getByText("로그인 필요")).toBeVisible();
  expect(screen.getByText("example.com · Chrome")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "로그인 완료 · 다시 읽기" }));
  await waitFor(() => expect(post).toHaveBeenCalledWith(login, expect.objectContaining({ method: "POST" })));
  expect(JSON.parse(String(post.mock.calls[0]![1]?.body))).toEqual({ request: "p1", retry: true });

  fireEvent.click(screen.getByRole("button", { name: "읽지 않고 계속" }));
  await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
  expect(JSON.parse(String(post.mock.calls[1]![1]?.body))).toEqual({ request: "p1", retry: false });
});

it("lists every action with the real values the site will receive before the user allows it", async () => {
  const post = vi.spyOn(globalThis, "fetch").mockResolvedValue(
    new Response(JSON.stringify({ decided: true }), { status: 200 }),
  );
  const decided = vi.fn();
  render(
    <CliPageRequest
      request={{
        id: "p2", url: "https://example.com/search", seconds: 60, browser: "ego-lite", browsers: ["ego-lite"],
        actions: [
          { type: "click", text: "로그인 버튼" },
          { type: "type", selector: "#q", text: "김해온 일정" },
          { type: "press", key: "Enter" },
          { type: "wait", ms: 500 },
        ],
      }}
      runner="Claude Code" endpoint={endpoint} disabled={false} onDecided={decided} />,
  );

  expect(screen.getByText("Claude Code가 이 페이지에서 동작한 뒤 읽으려 합니다")).toBeVisible();
  const steps = screen.getByRole("list", { name: "실행할 브라우저 동작" });
  expect([...steps.querySelectorAll("li")].map((item) => item.textContent)).toEqual([
    "클릭: “로그인 버튼”",
    "입력: #q ← 김해온 일정",
    "키 누르기: Enter",
    "기다리기: 500ms",
  ]);
  fireEvent.click(screen.getByRole("button", { name: "동작과 읽기 허용" }));
  await waitFor(() => expect(decided).toHaveBeenCalled());
  expect(JSON.parse(String(post.mock.calls[0]![1]?.body))).toEqual({ request: "p2", allow: true, browser: "ego-lite" });
});

it("shows how many approved actions ran before the read", () => {
  render(<CliPageReads pages={[{
    id: "p3", url: "https://example.com/search", status: "read", chars: 120, preview: "결과",
    actions: { done: 1, total: 2 },
  }]} />);

  expect(screen.getByText("페이지 읽음 · 동작 1/2 · 120자")).toBeVisible();
});
