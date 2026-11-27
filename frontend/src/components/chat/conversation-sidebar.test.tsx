import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, expect, it, vi } from "vitest";
import { useChatSidebarStore } from "@/stores";
import messages from "../../../messages/en.json";
import { ConversationSidebar } from "./conversation-sidebar";

const { renameConversation, fetchConversations, fetchShares } = vi.hoisted(() => ({
  renameConversation: vi.fn(),
  fetchConversations: vi.fn(),
  fetchShares: vi.fn(),
}));

vi.mock("@/hooks", () => ({
  useConversationShares: () => ({ shares: [], isLoading: false, fetchShares }),
  useConversations: () => ({
    conversations: [
      {
        id: "room-1",
        title: "Supply notices",
        created_at: "2026-11-26T00:00:00Z",
        is_archived: false,
      },
    ],
    currentConversationId: "room-1",
    fetchConversations,
    renameConversation,
  }),
}));

beforeEach(() => {
  vi.clearAllMocks();
  useChatSidebarStore.getState().close();
});

function renderSidebar(withDrawerOpener = false) {
  render(
    <NextIntlClientProvider
      locale="en"
      timeZone="UTC"
      messages={{ chat: messages.chat, appearance: messages.appearance }}
    >
      {withDrawerOpener && (
        <button type="button" onClick={useChatSidebarStore.getState().open}>
          Open conversation list
        </button>
      )}
      <ConversationSidebar />
    </NextIntlClientProvider>,
  );
}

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

it("handles IME Escape and rename Escape within the mobile modal before allowing it to close", async () => {
  renderSidebar(true);
  const opener = screen.getByRole("button", { name: "Open conversation list" });
  opener.focus();
  fireEvent.click(opener);
  const drawer = await screen.findByRole("dialog", { name: "Conversations" });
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
  await waitFor(() => expect(drawer).not.toBeInTheDocument());
  await waitFor(() => expect(opener).toHaveFocus());
});

it.each([false, true])(
  "returns focus from Share to its action menu (drawer=%s)",
  async (mobile) => {
    renderSidebar(mobile);
    const area = mobile
      ? await (async () => {
          fireEvent.click(screen.getByRole("button", { name: "Open conversation list" }));
          return within(await screen.findByRole("dialog", { name: "Conversations" }));
        })()
      : screen;
    const menu = area.getByRole("button", { name: "Actions for Supply notices" });

    await selectAction(menu, "Share");
    const share = await screen.findByRole("dialog", { name: "Share Conversation" });
    fireEvent.keyDown(within(share).getByRole("button", { name: "Close" }), { key: "Escape" });
    await waitFor(() => expect(share).not.toBeInTheDocument());
    await waitFor(() => expect(menu).toHaveFocus());
  },
);

it("adjusts the room list inside the drawer and restores focus in two Escape steps", async () => {
  renderSidebar(true);
  const opener = screen.getByRole("button", { name: "Open conversation list" });
  opener.focus();
  fireEvent.click(opener);
  const drawer = await screen.findByRole("dialog", { name: "Conversations" });
  const adjust = within(drawer).getByRole("button", { name: "Workspace layout" });
  adjust.focus();
  fireEvent.click(adjust);

  const panel = await screen.findByRole("dialog", { name: "Workspace layout" });
  const compact = within(panel).getByRole("radio", { name: "Compact" });
  const wide = within(panel).getByRole("radio", { name: "Wide" });
  fireEvent.click(compact);
  fireEvent.click(wide);
  const focused = within(panel).getByRole("radio", { name: "Focused" });
  fireEvent.click(focused);
  expect(focused).toBeChecked();
  expect(drawer).toHaveAttribute("data-density", "compact");
  expect(drawer).toHaveAttribute("data-room-width", "wide");
  fireEvent.click(within(panel).getByRole("button", { name: "Restore default layout" }));
  expect(
    within(within(panel).getByRole("group", { name: "Reading width" })).getByRole("radio", {
      name: "Standard",
    }),
  ).toBeChecked();
  expect(drawer).toHaveAttribute("data-density", "standard");
  expect(drawer).toHaveAttribute("data-room-width", "standard");

  fireEvent.keyDown(wide, { key: "Escape" });
  await waitFor(() => expect(panel).not.toBeInTheDocument());
  await waitFor(() => expect(adjust).toHaveFocus());
  fireEvent.keyDown(adjust, { key: "Escape" });
  await waitFor(() => expect(opener).toHaveFocus());
});
