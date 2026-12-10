import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, expect, it, vi } from "vitest";
import { apiClient } from "@/lib/api-client";
import { WorkspaceCopyProvider } from "@/lib/workspace-copy";
import { useCliRunGuardStore } from "@/stores/cli-run-guard-store";
import messages from "../../../messages/en.json";
import { AppearanceSettingsButton } from "../settings/appearance-settings-button";
import { CommandPalette } from "./command-palette";

const { push } = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }), usePathname: () => "/en/chat" }));
vi.mock("@/lib/active-route", () => ({ useActiveRoute: () => () => false }));
vi.mock("@/hooks", () => ({
  useAuth: () => ({ user: { email: "local@example.com" }, logout: vi.fn() }),
  useConversations: () => ({
    conversations: [],
    fetchConversations: vi.fn(),
    selectConversation: vi.fn(),
    startNewChat: vi.fn(),
  }),
}));

// cmdk measures its list; jsdom has neither API.
vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
Element.prototype.scrollIntoView ??= () => {};

beforeEach(() => {
  vi.restoreAllMocks();
  push.mockReset();
  useCliRunGuardStore.setState({ busy: false, pending: null, onStay: null });
  vi.spyOn(apiClient, "get").mockResolvedValue({ items: [{ id: "room-1", title: "Supply notices" }] });
});

function show(node: React.ReactNode) {
  return render(
    <NextIntlClientProvider locale="en" timeZone="UTC" messages={{ nav: messages.nav, commandPalette: messages.commandPalette, appearance: messages.appearance }}>
      <WorkspaceCopyProvider value="en">
        <main data-testid="workspace">{node}</main>
      </WorkspaceCopyProvider>
    </NextIntlClientProvider>,
  );
}

it("opens as a centered dialog over the workspace, not inside the work grid", async () => {
  show(<CommandPalette />);
  act(() => window.dispatchEvent(new CustomEvent("command-palette:open")));
  const dialog = await screen.findByRole("dialog", { name: messages.commandPalette.title });
  expect(screen.getByTestId("workspace")).not.toContainElement(dialog);
  await waitFor(() => expect(screen.getByPlaceholderText(messages.commandPalette.search)).toHaveFocus());
});

it("searches and moves from the palette itself", async () => {
  show(<CommandPalette />);
  act(() => window.dispatchEvent(new CustomEvent("command-palette:open")));
  const field = await screen.findByPlaceholderText(messages.commandPalette.search);
  fireEvent.change(field, { target: { value: messages.nav.notifications } });
  fireEvent.click(await screen.findByRole("option", { name: messages.nav.notifications }));
  expect(push).toHaveBeenCalledWith("/settings/notifications");
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
});

it("closes on Escape and ⌘K", async () => {
  show(<CommandPalette />);
  fireEvent.keyDown(document, { key: "k", metaKey: true });
  await screen.findByRole("dialog");
  fireEvent.keyDown(document, { key: "k", metaKey: true });
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  fireEvent.keyDown(document, { key: "k", ctrlKey: true });
  fireEvent.keyDown(await screen.findByRole("dialog"), { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
});

it("opens display settings as the full settings page", () => {
  show(<AppearanceSettingsButton />);
  fireEvent.click(screen.getByRole("button", { name: messages.appearance.title }));
  expect(push).toHaveBeenCalledWith("/settings/appearance");
});

it("asks before leaving a running chat for display settings", () => {
  useCliRunGuardStore.setState({ busy: true });
  show(<AppearanceSettingsButton />);
  fireEvent.click(screen.getByRole("button", { name: messages.appearance.title }));
  expect(push).not.toHaveBeenCalled();
  useCliRunGuardStore.getState().take()?.();
  expect(push).toHaveBeenCalledWith("/settings/appearance");
});
