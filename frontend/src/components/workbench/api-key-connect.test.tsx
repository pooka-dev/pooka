import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { ApiRunner } from "@/api/api-keys";
import { ApiKeyConnect } from "./api-key-connect";
import type { RuntimeInfo } from "./shared";

const KEY = "sk-ant-api03-SyntheticUiKey-0000-a1F3";

afterEach(() => {
  vi.restoreAllMocks();
  delete (window as Window & { agentKitDesktop?: unknown }).agentKitDesktop;
});

function anthropic(overrides: Partial<RuntimeInfo> = {}): RuntimeInfo & { id: ApiRunner } {
  return {
    label: "Anthropic API",
    installed: false,
    auth: "not_configured",
    protocol: "unknown",
    protected: false,
    available: false,
    location: "external",
    install_url: "https://platform.claude.com/settings/keys",
    detail: "API 키 연결 필요",
    model: null,
    ...overrides,
    id: "anthropic",
  };
}

function show(runtime: RuntimeInfo & { id: ApiRunner }, bridge?: object) {
  if (bridge) (window as Window & { agentKitDesktop?: unknown }).agentKitDesktop = bridge;
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(
    <QueryClientProvider client={client}>
      <ApiKeyConnect runtime={runtime} />
    </QueryClientProvider>,
  );
  return invalidate;
}

it("checks and saves a key through the desktop app, then forgets it from the screen", async () => {
  const saveApiKey = vi.fn().mockResolvedValue({ status: { engine: "anthropic", connected: true, hint: "a1F3" } });
  const invalidate = show(anthropic(), { saveApiKey, removeApiKey: vi.fn() });

  fireEvent.click(await screen.findByRole("button", { name: "API 키로 연결" }));
  const field = screen.getByLabelText("Anthropic API 키");
  expect(field).toHaveAttribute("type", "password");
  expect(field).toHaveFocus();
  expect(screen.getByText(/이 기기 → api\.anthropic\.com/)).toBeVisible();
  fireEvent.change(field, { target: { value: ` ${KEY} ` } });
  fireEvent.click(screen.getByRole("button", { name: "확인하고 저장" }));

  await waitFor(() => expect(saveApiKey).toHaveBeenCalledWith("anthropic", KEY));
  await waitFor(() => expect(screen.queryByLabelText("Anthropic API 키")).toBeNull());
  expect(invalidate).toHaveBeenCalled();
  expect(document.body.innerHTML.includes(KEY)).toBe(false);
});

it("keeps the typed key and shows the reason when the provider refuses it", async () => {
  const saveApiKey = vi.fn().mockResolvedValue({ error: "키가 올바르지 않습니다. 공급자 콘솔에서 키를 확인하세요." });
  show(anthropic(), { saveApiKey, removeApiKey: vi.fn() });

  fireEvent.click(await screen.findByRole("button", { name: "API 키로 연결" }));
  fireEvent.change(screen.getByLabelText("Anthropic API 키"), { target: { value: KEY } });
  fireEvent.click(screen.getByRole("button", { name: "확인하고 저장" }));

  expect(await screen.findByRole("alert")).toHaveTextContent("키가 올바르지 않습니다.");
  expect(screen.getByLabelText("Anthropic API 키")).toHaveValue(KEY);
  expect(screen.getByRole("link", { name: "Anthropic API 키 발급" })).toHaveAttribute(
    "href", "https://platform.claude.com/settings/keys",
  );
});

it("disconnects a saved key after confirmation", async () => {
  const removeApiKey = vi.fn().mockResolvedValue({ status: { engine: "anthropic", connected: false } });
  show(
    anthropic({ available: true, installed: true, detail: "연결됨 · ••••a1F3 · 이 기기 → api.anthropic.com" }),
    { saveApiKey: vi.fn(), removeApiKey },
  );
  expect(await screen.findByText("연결됨 · ••••a1F3 · 이 기기 → api.anthropic.com")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "연결 해제" }));
  const dialog = await screen.findByRole("dialog");
  fireEvent.click(within(dialog).getByRole("button", { name: "연결 해제" }));
  await waitFor(() => expect(removeApiKey).toHaveBeenCalledWith("anthropic"));
});

it("explains that keys need the desktop app in a browser", () => {
  show(anthropic());
  expect(screen.getByText("API 키는 데스크톱 앱에서 연결할 수 있습니다.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "API 키로 연결" })).toBeNull();
});
