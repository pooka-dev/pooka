import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useSettingsViewStore } from "@/stores/settings-view-store";
import { SettingsOverlay } from "./settings-overlay";

const navigation = vi.hoisted(() => ({ pathname: "/chat/room" }));
vi.mock("next/navigation", () => ({ usePathname: () => navigation.pathname }));
vi.mock("./settings-section-body", () => ({
  SettingsSectionBody: ({ section }: { section: string }) => <p>section:{section}</p>,
}));

beforeEach(() => {
  navigation.pathname = "/chat/room";
  window.history.replaceState(null, "", "/chat/room");
  useSettingsViewStore.setState({ section: null, invoker: null, returnTo: null });
});
afterEach(() => vi.restoreAllMocks());

function renderFrame() {
  return render(
    <div data-app-frame>
      <div data-testid="workspace">
        <button type="button">invoker</button>
        <textarea aria-label="composer" defaultValue="" />
      </div>
      <SettingsOverlay />
    </div>,
  );
}

it("covers the window while the chat underneath stays mounted and inert", async () => {
  renderFrame();
  const composer = screen.getByRole("textbox", { name: "composer" });
  fireEvent.change(composer, { target: { value: "작성 중인 초안" } });
  const invoker = screen.getByRole("button", { name: "invoker" });

  act(() => useSettingsViewStore.getState().open("runners", invoker));

  expect(screen.getByRole("dialog", { name: "설정" })).toBeInTheDocument();
  expect(screen.getByText("section:runners")).toBeInTheDocument();
  const workspace = screen.getByTestId("workspace");
  expect(workspace).toHaveAttribute("inert");
  expect(workspace).toHaveAttribute("aria-hidden", "true");
  expect(window.location.search).toBe("?settings=runners");
  await waitFor(() => expect(screen.getByRole("heading", { level: 2, name: "실행기" })).toHaveFocus());

  fireEvent.click(screen.getByRole("button", { name: "가명처리 확인" }));
  expect(screen.getByText("section:masking")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "가명처리 확인" })).toHaveAttribute("aria-current", "page");
  expect(window.location.search).toBe("?settings=masking");

  fireEvent.keyDown(screen.getByRole("button", { name: "가명처리 확인" }), { key: "Escape" });

  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(workspace).not.toHaveAttribute("inert");
  expect(workspace).not.toHaveAttribute("aria-hidden");
  expect(window.location.search).toBe("");
  expect(screen.getByRole("textbox", { name: "composer" })).toHaveValue("작성 중인 초안");
  await waitFor(() => expect(invoker).toHaveFocus());
});

it("opens the section named in the address and closes with the close button", async () => {
  window.history.replaceState(null, "", "/chat/room?settings=documents");
  renderFrame();

  expect(await screen.findByText("section:documents")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "설정 닫기" }));

  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  await waitFor(() => expect(document.activeElement).toBe(document.body));
});

it("ignores an unknown section in the address", () => {
  window.history.replaceState(null, "", "/chat/room?settings=unknown");
  renderFrame();
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it("closes when the screen changes underneath", () => {
  const view = renderFrame();
  act(() => useSettingsViewStore.getState().open("appearance", null));
  expect(screen.getByRole("dialog")).toBeInTheDocument();

  navigation.pathname = "/chat/other";
  view.rerender(
    <div data-app-frame>
      <div data-testid="workspace" />
      <SettingsOverlay />
    </div>,
  );

  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it("keeps attributes the frame set itself when settings close", () => {
  render(
    <div data-app-frame>
      <div data-testid="strip" aria-hidden="true" />
      <div data-testid="workspace" />
      <SettingsOverlay />
    </div>,
  );
  act(() => useSettingsViewStore.getState().open("runners", null));
  expect(screen.getByTestId("strip")).toHaveAttribute("inert");

  fireEvent.click(screen.getByRole("button", { name: "설정 닫기" }));

  expect(screen.getByTestId("strip")).toHaveAttribute("aria-hidden", "true");
  expect(screen.getByTestId("strip")).not.toHaveAttribute("inert");
  expect(screen.getByTestId("workspace")).not.toHaveAttribute("aria-hidden");
});

it("remembers the screen outside settings for the settings routes to return to", () => {
  window.history.replaceState(null, "", "/chat?id=room-1");
  renderFrame();
  expect(useSettingsViewStore.getState().returnTo).toBe("/chat?id=room-1");
});

it("falls back to the title for an unclaimed focus target only when focus is not already inside", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  try {
    renderFrame();
    act(() => useSettingsViewStore.getState().open("extensions", null, "discovered"));
    const close = screen.getByRole("button", { name: "설정 닫기" });
    act(() => close.focus());
    act(() => vi.advanceTimersByTime(1500));
    expect(close).toHaveFocus();
    expect(useSettingsViewStore.getState().focusTarget).toBeNull();

    act(() => {
      useSettingsViewStore.getState().close();
    });
    act(() => useSettingsViewStore.getState().open("extensions", null, "discovered"));
    act(() => (document.activeElement as HTMLElement | null)?.blur());
    act(() => vi.advanceTimersByTime(1500));
    expect(screen.getByRole("heading", { level: 2, name: "확장" })).toHaveFocus();
  } finally {
    vi.useRealTimers();
    act(() => {
      useSettingsViewStore.getState().close();
    });
  }
});
