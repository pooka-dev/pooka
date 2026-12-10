import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, expect, it, vi } from "vitest";
import { apiClient } from "@/lib/api-client";
import { WorkspaceCopyProvider } from "@/lib/workspace-copy";
import { useCliRunGuardStore } from "@/stores/cli-run-guard-store";
import messages from "../../../messages/en.json";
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

it.each([
  <div key="guard" role="alertdialog" aria-label="Stop the run?" />,
  <div key="share" role="dialog" data-state="open" aria-label="Share" />,
])("does not stack on another open modal from the keyboard", (modal) => {
  show(
    <>
      {modal}
      <CommandPalette />
    </>,
  );
  fireEvent.keyDown(document, { key: "k", metaKey: true });
  expect(screen.queryByRole("dialog", { name: messages.commandPalette.title })).not.toBeInTheDocument();
});

it("leaves focus to a run guard instead of pulling it back on close", async () => {
  useCliRunGuardStore.setState({ busy: true });
  const opener = document.createElement("button");
  document.body.append(opener);
  show(<CommandPalette />);
  act(() => window.dispatchEvent(new CustomEvent("command-palette:open", { detail: opener })));
  fireEvent.click(await screen.findByRole("option", { name: messages.nav.notifications }));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  await new Promise((resolve) => setTimeout(resolve, 50));
  expect(opener).not.toHaveFocus();
  expect(push).not.toHaveBeenCalled();
  opener.remove();
});
