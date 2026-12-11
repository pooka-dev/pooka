import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { apiClient } from "@/lib/api-client";
import { useAuthStore } from "@/stores";
import { useSettingsViewStore } from "@/stores/settings-view-store";
import { UsagePageViews, UsageStatisticsSettings } from "./usage-statistics";

let pathname = "/ko/chat";
vi.mock("next/navigation", () => ({ usePathname: () => pathname }));

beforeEach(() => {
  pathname = "/ko/chat";
  useAuthStore.setState({ user: { id: "user-1" } as never });
});
afterEach(() => vi.restoreAllMocks());

function show(node: React.ReactNode) {
  return render(<QueryClientProvider client={new QueryClient()}>{node}</QueryClientProvider>);
}

it("hides the switch in builds without usage-statistics IDs", async () => {
  const get = vi.spyOn(apiClient, "get").mockResolvedValue({ available: false, consent: null });
  const { container } = show(<UsageStatisticsSettings />);
  await waitFor(() => expect(get).toHaveBeenCalled());
  expect(container).toBeEmptyDOMElement();
});

it("starts off and opts the device in only when the user ticks the box", async () => {
  vi.spyOn(apiClient, "get").mockResolvedValue({ available: true, consent: null });
  const put = vi.spyOn(apiClient, "put").mockResolvedValue({ available: true, consent: "granted" });
  show(<UsageStatisticsSettings />);
  const box = await screen.findByRole("checkbox", { name: "사용 통계 보내기(선택)" });
  expect(box).not.toBeChecked();
  expect(screen.getByText(/확장 기능 종류별 연동·사용\(실행기별\)/)).toBeVisible();
  expect(screen.getByText(/확장·연결·플러그인의 이름과 주소, 폴더 경로는 보내지 않습니다/)).toBeVisible();
  fireEvent.click(box);
  await waitFor(() => expect(put).toHaveBeenCalledWith("/workbench/analytics", { granted: true }));
  await waitFor(() => expect(box).toBeChecked());
});

it("reports page changes only after opt-in", async () => {
  const get = vi.spyOn(apiClient, "get").mockResolvedValue({ available: true, consent: "denied" });
  const post = vi.spyOn(apiClient, "post").mockResolvedValue(undefined);
  const denied = show(<UsagePageViews />);
  await waitFor(() => expect(get).toHaveBeenCalledTimes(1));
  await new Promise((resolve) => setTimeout(resolve, 50));
  expect(post).not.toHaveBeenCalled();
  denied.unmount();

  get.mockResolvedValue({ available: true, consent: "granted" });
  const client = new QueryClient();
  const view = render(<QueryClientProvider client={client}><UsagePageViews /></QueryClientProvider>);
  await waitFor(() => expect(post).toHaveBeenCalledWith("/workbench/analytics/page-views", { path: "/ko/chat" }));
  pathname = "/ko/settings/runtime";
  view.rerender(<QueryClientProvider client={client}><UsagePageViews /></QueryClientProvider>);
  await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
  expect(post).toHaveBeenLastCalledWith("/workbench/analytics/page-views", { path: "/ko/settings/runtime" });
});

it("puts focus on the switch when opened from the added-items notice", async () => {
  vi.spyOn(apiClient, "get").mockResolvedValue({ available: true, consent: "granted" });
  useSettingsViewStore.setState({ section: "app", focusTarget: "usage-statistics" });
  show(<UsageStatisticsSettings />);
  const box = await screen.findByRole("checkbox", { name: "사용 통계 보내기(선택)" });
  await waitFor(() => expect(box).toHaveFocus());
  expect(useSettingsViewStore.getState().focusTarget).toBeNull();
  useSettingsViewStore.setState({ section: null, focusTarget: null });
});
