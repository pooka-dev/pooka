import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import type { TokenUsageList } from "@/api/token-usage";
import { apiClient } from "@/lib/api-client";
import { WorkspaceCopyProvider } from "@/lib/workspace-copy";
import { ReplyTokenUsage, ReplyUsageContext, TokenUsageSummary, useReplyUsage } from "./token-usage";

afterEach(() => vi.restoreAllMocks());

const room = "ded1c777-dfe9-44c8-9198-90d437ef4189";
const totals: TokenUsageList = {
  items: [
    {
      engine: "anthropic",
      turns: 3,
      input_tokens: 12000,
      output_tokens: 3400,
      total_tokens: 15400,
      cache_read_tokens: 0,
      cache_write_tokens: 0,
    },
  ],
  total: 1,
};

function show(node: ReactNode, locale: "ko" | "en" = "ko") {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <WorkspaceCopyProvider value={locale}>{node}</WorkspaceCopyProvider>
    </QueryClientProvider>,
  );
}

it("writes a reply's usage compactly in the workspace language", () => {
  show(
    <ReplyTokenUsage
      usage={{
        engine: "google",
        model: "gemini-4-argon",
        input_tokens: 40,
        output_tokens: 15,
        total_tokens: 55,
        cache_read_tokens: 16,
        cache_write_tokens: 0,
      }}
    />,
    "en",
  );
  const line = screen.getByTestId("reply-token-usage");
  expect(line).toHaveTextContent("40 input · 15 output tokens · 16 cached");
  expect(line).toHaveAttribute("title", "gemini-4-argon · 55 tokens total");
});

it("totals a runner across saved chats, or in the open room", async () => {
  const get = vi.spyOn(apiClient, "get").mockResolvedValue(totals);
  show(<TokenUsageSummary engine="anthropic" />);
  const summary = await screen.findByTestId("token-usage-anthropic");
  expect(summary).toHaveTextContent(
    "저장된 대화의 토큰 사용량 · 3회 · 입력 12,000 · 출력 3,400 · 합계 15,400 토큰",
  );
  expect(get).toHaveBeenCalledWith("/workbench/runtime/token-usage", expect.anything());

  show(<TokenUsageSummary engine="anthropic" room={room} />);
  expect(await screen.findByText("이 방의 토큰 사용량")).toBeInTheDocument();
  expect(get).toHaveBeenCalledWith(`/workbench/runtime/rooms/${room}/token-usage`, expect.anything());
});

it("attaches the just-saved run's usage to the last message when its id did not match", () => {
  const usage = { ...totals.items[0]!, engine: "openai" as const, model: "gpt-5.6-sol" };
  const saved = { ...usage, input_tokens: 1 };
  function Row({ id, isLast }: { id: string; isLast: boolean }) {
    const found = useReplyUsage(id, isLast);
    return <p data-testid={id}>{found ? found.input_tokens : "none"}</p>;
  }
  show(
    <ReplyUsageContext.Provider value={{ byId: new Map([["history-1", saved]]), latest: usage }}>
      <Row id="history-1" isLast={false} />
      <Row id="cli-reply" isLast={false} />
      <Row id="adopted-elsewhere" isLast />
    </ReplyUsageContext.Provider>,
  );
  expect(screen.getByTestId("history-1")).toHaveTextContent("1");
  expect(screen.getByTestId("cli-reply")).toHaveTextContent("none");
  expect(screen.getByTestId("adopted-elsewhere")).toHaveTextContent("12000");
});

it("shows nothing for a runner without saved usage", async () => {
  const get = vi.spyOn(apiClient, "get").mockResolvedValue(totals);
  show(<TokenUsageSummary engine="openai" />);
  await vi.waitFor(() => expect(get).toHaveBeenCalled());
  expect(screen.queryByTestId("token-usage-openai")).toBeNull();
});
