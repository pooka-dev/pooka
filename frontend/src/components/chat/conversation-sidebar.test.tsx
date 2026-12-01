import { useState } from "react";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { WorkspaceCopyProvider } from "@/lib/workspace-copy";
import { beforeEach, expect, it, vi } from "vitest";
import { useChatSidebarStore } from "@/stores";
import messages from "../../../messages/en.json";
import { ConversationSidebar } from "./conversation-sidebar";

const { renameConversation, fetchConversations, fetchShares, startNewChat } = vi.hoisted(() => ({
  renameConversation: vi.fn(),
  fetchConversations: vi.fn(),
  fetchShares: vi.fn(),
  startNewChat: vi.fn(),
}));

vi.mock("@/hooks", () => ({
  useAuth: () => ({ isAuthenticated: true, user: { email: "local@example.com" }, logout: vi.fn() }),
  useConversationShares: () => ({ shares: [], isLoading: false, fetchShares }),
  useConversations: () => ({
    conversations: [
      {
        id: "room-1",
        title: "Supply notices",
        created_at: "2026-11-26T00:00:00Z",
        is_archived: false,
      },
      {
        id: "room-2",
        title: "Previous supplier",
        created_at: "2026-11-25T00:00:00Z",
        is_archived: true,
      },
    ],
    currentConversationId: "room-1",
    fetchConversations,
    renameConversation,
    startNewChat,
  }),
}));

beforeEach(() => {
  vi.clearAllMocks();
  useChatSidebarStore.getState().close();
});

function renderSidebar(withDrawerOpener = false, onSchedule?: () => void, startsDocked = !withDrawerOpener) {
  function Example() {
    const [docked, setDocked] = useState(startsDocked);
    return (
    <NextIntlClientProvider
      locale="en"
      timeZone="UTC"
      messages={{ chat: messages.chat, appearance: messages.appearance, nav: messages.nav }}
    >
      {withDrawerOpener && (
        <button type="button" data-room-list-opener onClick={() => { setDocked(false); useChatSidebarStore.getState().open(); }}>
          Open conversation list
        </button>
      )}
      <WorkspaceCopyProvider value="en"><ConversationSidebar docked={docked} onSchedule={onSchedule} /></WorkspaceCopyProvider>
    </NextIntlClientProvider>
    );
  }
  render(<Example />);
}

it("keeps the selected list when moving to the compact sidebar", async () => {
  const onSchedule = vi.fn(() => useChatSidebarStore.getState().close());
  renderSidebar(true, onSchedule, true);
  const sidebar = within(screen.getByRole("complementary", { name: "Conversations" }));
  const navigation = within(sidebar.getByRole("navigation", { name: "Chat views" }));
  expect(navigation.getByRole("button", { name: "Conversations" })).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(navigation.getByRole("button", { name: "Archived" }));
  expect(sidebar.getByRole("button", { name: "Previous supplier" })).toBeVisible();
  expect(sidebar.queryByRole("button", { name: "Supply notices" })).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Open conversation list" }));
  const drawer = within(await screen.findByRole("complementary", { name: "Conversations" }));
  expect(drawer.getByRole("button", { name: "Archived" })).toHaveAttribute("aria-pressed", "true");
  expect(drawer.getByText("Archived conversations")).toBeVisible();
  fireEvent.click(drawer.getByRole("button", { name: "Schedules" }));
  expect(onSchedule).toHaveBeenCalledOnce();
  await waitFor(() => expect(screen.queryByRole("complementary", { name: "Conversations" })).toBeNull());
});

it("returns to recent conversations when starting a chat from the archived drawer", async () => {
  renderSidebar(true);
  fireEvent.click(screen.getByRole("button", { name: "Open conversation list" }));
  const drawer = within(await screen.findByRole("complementary", { name: "Conversations" }));
  fireEvent.click(drawer.getByRole("button", { name: "Archived" }));
  fireEvent.click(drawer.getByRole("button", { name: "New Chat" }));
  expect(startNewChat).toHaveBeenCalledOnce();
  fireEvent.click(screen.getByRole("button", { name: "Open conversation list" }));
  const sidebar = within(await screen.findByRole("complementary", { name: "Conversations" }));
  expect(sidebar.getByRole("button", { name: "Conversations" })).toHaveAttribute("aria-pressed", "true");
  expect(sidebar.getByRole("button", { name: "Supply notices" })).toBeVisible();
});

async function selectAction(menu: HTMLElement, name: string) {
  menu.focus();
  fireEvent.keyDown(menu, { key: "Enter" });
  fireEvent.click(await screen.findByRole("menuitem", { name }));
}

it("cancels or saves inline rename once and returns keyboard focus to the action menu", async () => {
  renderSidebar();
  const menu = screen.getByRole("button", { name: "Actions for Supply notices" });

  async function beginRename(title: string) {
    await selectAction(menu, "Rename");
    const field = await screen.findByRole("textbox", { name: "Rename conversation" });
    await waitFor(() => expect(field).toHaveFocus());
    fireEvent.change(field, { target: { value: title } });
    return field;
  }

  const cancelled = await beginRename("Do not save");
  fireEvent.keyDown(cancelled, { key: "Escape" });
  fireEvent.blur(cancelled);
  await waitFor(() => expect(menu).toHaveFocus());
  expect(renameConversation).not.toHaveBeenCalled();
  expect(screen.getByRole("button", { name: "Supply notices" })).toHaveAttribute(
    "aria-current",
    "page",
  );

  const committed = await beginRename("Updated shipping notices");
  fireEvent.keyDown(committed, { key: "Enter" });
  fireEvent.blur(committed);
  await waitFor(() => expect(menu).toHaveFocus());
  expect(renameConversation).toHaveBeenCalledTimes(1);
  expect(renameConversation).toHaveBeenCalledWith("room-1", "Updated shipping notices");
});

it("handles IME Escape and rename Escape within the compact sidebar before allowing it to close", async () => {
  renderSidebar(true);
  const opener = screen.getByRole("button", { name: "Open conversation list" });
  opener.focus();
  fireEvent.click(opener);
  const drawer = await screen.findByRole("complementary", { name: "Conversations" });
  const menu = within(drawer).getByRole("button", { name: "Actions for Supply notices" });

  await selectAction(menu, "Rename");
  const input = await within(drawer).findByRole("textbox", { name: "Rename conversation" });
  await waitFor(() => expect(input).toHaveFocus());
  fireEvent.change(input, { target: { value: "조합 중인 이름" } });
  fireEvent.keyDown(input, { key: "Escape", isComposing: true });
  expect(input).toHaveFocus();
  expect(input).toHaveValue("조합 중인 이름");
  expect(drawer).toBeInTheDocument();

  fireEvent.keyDown(input, { key: "Escape" });
  await waitFor(() => expect(menu).toHaveFocus());
  expect(drawer).toBeInTheDocument();
  expect(renameConversation).not.toHaveBeenCalled();

  fireEvent.keyDown(menu, { key: "Escape" });
  await waitFor(() => expect(drawer).not.toBeVisible());
  await waitFor(() => expect(opener).toHaveFocus());
});

it.each([false, true])(
  "returns focus from Share to its action menu (drawer=%s)",
  async (mobile) => {
    renderSidebar(mobile);
    const area = mobile
      ? await (async () => {
          fireEvent.click(screen.getByRole("button", { name: "Open conversation list" }));
          return within(await screen.findByRole("complementary", { name: "Conversations" }));
        })()
      : screen;
    const menu = area.getByRole("button", { name: "Actions for Supply notices" });

    await selectAction(menu, "Share");
    const share = await screen.findByRole("complementary", { name: "Share Conversation" });
    fireEvent.keyDown(within(share).getByRole("button", { name: "Close" }), { key: "Escape" });
    await waitFor(() => expect(share).not.toBeInTheDocument());
    await waitFor(() => expect(menu).toHaveFocus());
  },
);
