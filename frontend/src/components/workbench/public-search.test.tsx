import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { apiClient } from "@/lib/api-client";
import { PublicSearch } from "./public-search";

afterEach(() => vi.restoreAllMocks());
function setup() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <PublicSearch path="/room" select={() => {}} />
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByText("공개 웹에서 페이지 찾기"));
  return {
    input: screen.getByLabelText("공개 자료 검색어"),
    submit: screen.getByRole("button", { name: "검색어 보내기" }),
  };
}

it("only links to the returned inspected query when browser verification is needed", async () => {
  const inspected = "https://duckduckgo.com/?q=checked";
  const call = vi.spyOn(apiClient, "post").mockResolvedValue({ browser_url: inspected });
  const { input, submit } = setup();
  fireEvent.change(input, { target: { value: "sample" } });
  expect(screen.queryByRole("link")).toBeNull();
  fireEvent.click(submit);
  expect(await screen.findByRole("link")).toHaveAttribute("href", inspected);
  expect(call).toHaveBeenCalledTimes(1);
  fireEvent.change(input, { target: { value: "edited" } });
  expect(screen.queryByRole("link")).toBeNull();
});

it("ignores a late challenge response after editing or replacing its search", async () => {
  let resolve: (obj: unknown) => void = () => {};
  const oldRequest = new Promise((r) => {
    resolve = r;
  });
  const call = vi
    .spyOn(apiClient, "post")
    .mockReturnValueOnce(oldRequest)
    .mockResolvedValue([{ title: "두 번째 결과", url: "https://example.org/" }]);
  const { input, submit } = setup();
  fireEvent.change(input, { target: { value: "first" } });
  fireEvent.click(submit);
  await waitFor(() => expect(call).toHaveBeenCalledTimes(1));
  fireEvent.change(input, { target: { value: "second" } });
  expect(call.mock.calls[0]?.[2]?.signal?.aborted).toBe(true);
  fireEvent.click(submit);
  expect(await screen.findByRole("button", { name: /두 번째 결과/ })).toBeVisible();
  await act(async () => resolve({ browser_url: "https://duckduckgo.com/?q=first" }));
  expect(screen.queryByRole("link")).toBeNull();
  expect(screen.getByRole("button", { name: /두 번째 결과/ })).toBeVisible();
});
