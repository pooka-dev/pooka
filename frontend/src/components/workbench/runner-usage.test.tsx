import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { RunnerUsage } from "@/api/runner-usage";
import { apiClient } from "@/lib/api-client";
import { RunnerUsagePanel } from "./runner-usage";

beforeEach(() => window.localStorage.clear());
afterEach(() => vi.restoreAllMocks());

const report: RunnerUsage = {
  engine: "claude",
  available: true,
  checked_at: "2026-12-06T00:00:00+00:00",
  detail: null,
  windows: [
    { id: "session", label: "session", used_percent: 12, resets_at: null, resets_text: "Dec 6 at 6:49am (Asia/Seoul)" },
    { id: "week-fable", label: "week (Fable)", used_percent: 0, resets_at: null, resets_text: null },
  ],
};

function show() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <RunnerUsagePanel engine="claude" label="Claude Code" />
    </QueryClientProvider>,
  );
}

it("shows each usage window with a bar and reset time", async () => {
  const get = vi.spyOn(apiClient, "get").mockResolvedValue(report);
  show();
  const session = await screen.findByTestId("runner-usage-claude-session");
  expect(session).toHaveTextContent("현재 세션");
  expect(session).toHaveTextContent("12% 사용 · Dec 6 at 6:49am (Asia/Seoul) 초기화");
  expect(screen.getByTestId("runner-usage-claude-week-fable")).toHaveTextContent("Week (Fable)");
  expect(screen.getAllByRole("progressbar")[0]).toHaveAttribute("aria-valuenow", "12");
  expect(get).toHaveBeenCalledWith("/workbench/runtime/runner-usage/claude", expect.objectContaining({ params: undefined }));

  fireEvent.click(screen.getByRole("button", { name: "지금 확인" }));
  await waitFor(() => expect(get).toHaveBeenCalledWith("/workbench/runtime/runner-usage/claude", { params: { refresh: "true" } }));
});

it("turning it off stops checking and is remembered", async () => {
  const get = vi.spyOn(apiClient, "get").mockResolvedValue(report);
  show();
  await screen.findByTestId("runner-usage-claude-session");
  fireEvent.click(screen.getByRole("switch", { name: "Claude Code 사용량 주기적 조회" }));
  expect(window.localStorage.getItem("pooka.runner-usage.claude")).toBe("off");
  expect(screen.queryByTestId("runner-usage-claude-session")).toBeNull();
  const calls = get.mock.calls.length;
  show();
  expect(get.mock.calls.length).toBe(calls);
});

it("shows the reason when usage cannot be read", async () => {
  vi.spyOn(apiClient, "get").mockResolvedValue({ ...report, available: false, windows: [], detail: "사용량을 확인하지 못했습니다. 로그인 상태를 점검한 뒤 다시 시도하세요." });
  show();
  expect(await screen.findByText("사용량을 확인하지 못했습니다. 로그인 상태를 점검한 뒤 다시 시도하세요.")).toBeInTheDocument();
});

it("a failed manual check shows its error", async () => {
  const get = vi.spyOn(apiClient, "get").mockResolvedValueOnce(report).mockRejectedValueOnce(new Error("network down"));
  show();
  await screen.findByTestId("runner-usage-claude-session");
  fireEvent.click(screen.getByRole("button", { name: "지금 확인" }));
  expect(await screen.findByText(/network down/)).toBeInTheDocument();
  expect(get).toHaveBeenCalledTimes(2);
});
