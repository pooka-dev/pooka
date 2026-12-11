import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { toast } from "sonner";
import { apiClient } from "@/lib/api-client";
import { useAuthStore } from "@/stores";
import { useSettingsViewStore } from "@/stores/settings-view-store";
import { UsageScopeNotice } from "./usage-scope-notice";

let pathname = "/ko/chat";
const push = vi.fn();
vi.mock("next/navigation", () => ({ usePathname: () => pathname, useRouter: () => ({ push }) }));
vi.mock("sonner", () => ({ toast: Object.assign(vi.fn(() => "notice-1"), { dismiss: vi.fn() }) }));

type ToastOptions = {
  duration: number;
  action: { onClick: () => void };
  cancel: { onClick: () => void };
  onDismiss: () => void;
};

beforeEach(() => {
  pathname = "/ko/chat";
  push.mockClear();
  useAuthStore.setState({ user: { id: "user-1" } as never });
  useSettingsViewStore.setState({ section: null, focusTarget: null });
  vi.mocked(toast).mockClear();
});
afterEach(() => vi.restoreAllMocks());

function show(status: object) {
  vi.spyOn(apiClient, "get").mockResolvedValue(status);
  const post = vi
    .spyOn(apiClient, "post")
    .mockResolvedValue({ available: true, consent: "granted", scope_notice: false });
  const view = render(
    <QueryClientProvider client={new QueryClient()}>
      <UsageScopeNotice />
    </QueryClientProvider>,
  );
  return { post, view };
}

async function shownOptions(): Promise<ToastOptions> {
  await waitFor(() => expect(toast).toHaveBeenCalledTimes(1));
  return vi.mocked(toast).mock.calls[0]?.[1] as unknown as ToastOptions;
}

it("stays until closed for a device that agreed to the earlier list", async () => {
  show({ available: true, consent: "granted", scope_notice: true });
  const options = await shownOptions();
  expect(vi.mocked(toast).mock.calls[0]?.[0]).toMatch(/사용 통계 항목이 늘었습니다/);
  expect(options.duration).toBe(Infinity);
});

it("records the notice once when closed, even if the toast also reports a dismiss", async () => {
  const { post } = show({ available: true, consent: "granted", scope_notice: true });
  const options = await shownOptions();
  options.cancel.onClick();
  options.onDismiss();
  await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
  expect(post).toHaveBeenCalledWith("/workbench/analytics/scope-notice", {});
});

it("opens settings on the usage-statistics switch and records the notice", async () => {
  const { post } = show({ available: true, consent: "granted", scope_notice: true });
  const options = await shownOptions();
  options.action.onClick();
  await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
  expect(useSettingsViewStore.getState().section).toBe("app");
  expect(useSettingsViewStore.getState().focusTarget).toBe("usage-statistics");
});

it("goes to the app settings page when already on a settings page", async () => {
  pathname = "/ko/settings/runtime";
  const { post } = show({ available: true, consent: "granted", scope_notice: true });
  const options = await shownOptions();
  options.action.onClick();
  await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
  expect(push).toHaveBeenCalledWith("/ko/settings/app");
  expect(useSettingsViewStore.getState().section).toBeNull();
  expect(useSettingsViewStore.getState().focusTarget).toBe("usage-statistics");
});

it("closes without recording when statistics are turned off while it is shown", async () => {
  const get = vi
    .spyOn(apiClient, "get")
    .mockResolvedValue({ available: true, consent: "granted", scope_notice: true });
  const post = vi.spyOn(apiClient, "post").mockResolvedValue({});
  const client = new QueryClient();
  render(
    <QueryClientProvider client={client}>
      <UsageScopeNotice />
    </QueryClientProvider>,
  );
  await waitFor(() => expect(toast).toHaveBeenCalledTimes(1));
  expect(get).toHaveBeenCalled();
  client.setQueryData(["analytics", "user-1"], { available: true, consent: "denied", scope_notice: false });
  await waitFor(() => expect(toast.dismiss).toHaveBeenCalledWith("usage-scope-notice"));
  expect(post).not.toHaveBeenCalled();
});

it("shows nothing for a device that agreed to the current list", async () => {
  const get = vi.spyOn(apiClient, "get").mockResolvedValue({ available: true, consent: "granted" });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <UsageScopeNotice />
    </QueryClientProvider>,
  );
  await waitFor(() => expect(get).toHaveBeenCalled());
  await new Promise((resolve) => setTimeout(resolve, 50));
  expect(toast).not.toHaveBeenCalled();
});
