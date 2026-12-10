import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { ChatDetailPanel } from "@/components/chat/chat-detail-panel";
import { useWorkspaceViewStore, workspaceViewDefaults } from "@/stores/workspace-view-store";
import {
  useWorkspaceGrid,
  useWorkspacePanes,
  WorkspaceGridHost,
  WorkspaceLayoutProvider,
  WorkspacePanesProvider,
} from "./workspace-grid";

const frameWidth = { value: 1440 };

beforeEach(() => {
  frameWidth.value = 1440;
  // jsdom has no PointerEvent, so pointer coordinates would be dropped.
  vi.stubGlobal("PointerEvent", class extends MouseEvent {
    pointerId: number;
    constructor(type: string, init: PointerEventInit = {}) {
      super(type, init);
      this.pointerId = init.pointerId ?? 0;
    }
  });
  vi.stubGlobal("ResizeObserver", class {
    observe() {}
    disconnect() {}
  });
  Object.defineProperty(HTMLElement.prototype, "clientWidth", {
    configurable: true,
    get(this: HTMLElement) {
      return this.dataset.testid === "frame" ? frameWidth.value : 0;
    },
  });
  Object.defineProperty(HTMLElement.prototype, "clientHeight", {
    configurable: true,
    get(this: HTMLElement) {
      return this.dataset.testid === "frame" ? 900 : 0;
    },
  });
  useWorkspaceViewStore.setState({ ...workspaceViewDefaults, ready: true });
});

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
  useWorkspaceViewStore.setState({ ...workspaceViewDefaults, ready: false });
});

function Announcement() {
  const { announcement } = useWorkspacePanes();
  return <p data-testid="announcement">{announcement ? `${announcement.title} ${announcement.position}/${announcement.total}` : ""}</p>;
}

function Harness() {
  const [frame, setFrame] = useState<HTMLDivElement | null>(null);
  const [slot, setSlot] = useState<HTMLDivElement | null>(null);
  const [open, setOpen] = useState({ document: true, sources: true });
  const { host, layout, panes } = useWorkspaceGrid(frame, slot, "tools", 640);
  return (
    <WorkspaceGridHost.Provider value={host}>
      <WorkspaceLayoutProvider value={layout}>
        <WorkspacePanesProvider value={panes}>
          <div ref={setFrame} data-testid="frame">
            <main />
            <div ref={setSlot} />
          </div>
          {open.document && <ChatDetailPanel pane="document" title="문서 작업" closeLabel="문서 닫기"
            focusOnOpen={false} onClose={() => setOpen((current) => ({ ...current, document: false }))}>본문</ChatDetailPanel>}
          {open.sources && <ChatDetailPanel pane="sources" title="출처" closeLabel="출처 닫기"
            focusOnOpen={false} onClose={() => setOpen((current) => ({ ...current, sources: false }))}>출처 목록</ChatDetailPanel>}
          <Announcement />
        </WorkspacePanesProvider>
      </WorkspaceLayoutProvider>
    </WorkspaceGridHost.Provider>
  );
}

const order = () => Array.from(document.querySelector("[data-workspace-grid]")!.children,
  (child) => (child as HTMLElement).dataset.workspacePane);

it("moves a grid pane with the keyboard, saves the order and announces the new position", async () => {
  render(<Harness />);
  await waitFor(() => expect(order()).toEqual(["document", "sources"]));
  const grip = screen.getByRole("button", { name: "출처 패널 위치 이동" });
  grip.focus();
  fireEvent.keyDown(grip, { key: "ArrowLeft" });
  await waitFor(() => expect(order()).toEqual(["sources", "document"]));
  expect(useWorkspaceViewStore.getState().paneOrder).toEqual(["sources", "document"]);
  expect(screen.getByTestId("announcement")).toHaveTextContent("출처 1/2");
  expect(grip).toHaveFocus();

  fireEvent.keyDown(grip, { key: "End" });
  await waitFor(() => expect(order()).toEqual(["document", "sources"]));
  fireEvent.keyDown(grip, { key: "ArrowRight" });
  expect(useWorkspaceViewStore.getState().paneOrder).toEqual(["document", "sources"]);
});

it("reopens panes in the saved order", async () => {
  useWorkspaceViewStore.setState({ paneOrder: ["sources", "document"] });
  render(<Harness />);
  await waitFor(() => expect(order()).toEqual(["sources", "document"]));
});

it("moves a pane by dragging its grip past the neighbor's middle", async () => {
  render(<Harness />);
  await waitFor(() => expect(order()).toEqual(["document", "sources"]));
  const [first, second] = Array.from(document.querySelectorAll<HTMLElement>("[data-workspace-grid] > *"));
  first!.getBoundingClientRect = () => ({ left: 800, width: 400, top: 0, height: 900 }) as DOMRect;
  second!.getBoundingClientRect = () => ({ left: 1200, width: 240, top: 0, height: 900 }) as DOMRect;
  const grip = within(first!).getByRole("button", { name: "문서 작업 패널 위치 이동" });
  grip.setPointerCapture = () => {};
  fireEvent.pointerDown(grip, { pointerId: 1, button: 0, clientX: 810, clientY: 10 });
  fireEvent.pointerMove(grip, { pointerId: 1, clientX: 1400, clientY: 10 });
  expect(second).toHaveAttribute("data-pane-drop", "after");
  expect(document.documentElement).toHaveAttribute("data-workspace-moving");
  fireEvent.pointerUp(grip, { pointerId: 1, clientX: 1400, clientY: 10 });
  await waitFor(() => expect(order()).toEqual(["sources", "document"]));
  expect(second).not.toHaveAttribute("data-pane-drop");
  expect(document.documentElement).not.toHaveAttribute("data-workspace-moving");
});

it("cancels a pane drag with Escape without closing the panel", async () => {
  render(<Harness />);
  await waitFor(() => expect(order()).toEqual(["document", "sources"]));
  const first = document.querySelector<HTMLElement>("[data-workspace-grid] > *")!;
  const grip = within(first).getByRole("button", { name: "문서 작업 패널 위치 이동" });
  grip.setPointerCapture = () => {};
  fireEvent.pointerDown(grip, { pointerId: 1, button: 0, clientX: 810, clientY: 10 });
  fireEvent.pointerMove(grip, { pointerId: 1, clientX: 1400, clientY: 10 });
  fireEvent.keyDown(grip, { key: "Escape" });
  fireEvent.pointerUp(grip, { pointerId: 1, clientX: 1400, clientY: 10 });
  expect(order()).toEqual(["document", "sources"]);
  expect(screen.getByRole("complementary", { name: "문서 작업" })).toBeInTheDocument();
});

it("resizes a side-by-side pane within its range and keeps the chat minimum", async () => {
  render(<Harness />);
  const divider = await screen.findByRole("separator", { name: "출처 너비 조절" });
  // 1440 frame - 640 main minimum = 800: the last pane shrinks to its minimum first, then the one before it.
  expect(divider).toHaveAttribute("aria-valuenow", "360");
  expect(divider).toHaveAttribute("aria-valuemin", "360");
  expect(divider).toHaveAttribute("aria-disabled", "true");
  expect(screen.getByRole("separator", { name: "문서 작업 너비 조절" })).toHaveAttribute("aria-valuenow", "438");
  expect(screen.getByTestId("frame").style.getPropertyValue("--workspace-tools-width")).toBe("800px");
});

it("saves a pane width from the divider keys and restores it after a reopen", async () => {
  frameWidth.value = 2400;
  const { unmount } = render(<Harness />);
  const divider = await screen.findByRole("separator", { name: "출처 너비 조절" });
  expect(divider).toHaveAttribute("aria-valuenow", "440");
  expect(divider).toHaveAttribute("aria-valuemax", "720");
  divider.focus();
  fireEvent.keyDown(divider, { key: "ArrowLeft" });
  expect(useWorkspaceViewStore.getState().paneWidths).toEqual({ sources: 448 });
  fireEvent.keyDown(divider, { key: "End" });
  expect(useWorkspaceViewStore.getState().paneWidths).toEqual({ sources: 720 });
  fireEvent.keyDown(divider, { key: "Home" });
  expect(useWorkspaceViewStore.getState().paneWidths).toEqual({ sources: 360 });
  unmount();
  render(<Harness />);
  expect(await screen.findByRole("separator", { name: "출처 너비 조절" })).toHaveAttribute("aria-valuenow", "360");
  expect(document.querySelector("[data-workspace-pane=sources]")).toHaveStyle({ "--workspace-pane-width": "361px" });
});

it("keeps reordering in the stacked arrangement, where panes take the full row without a width divider", async () => {
  frameWidth.value = 720;
  render(<Harness />);
  await waitFor(() => expect(document.querySelector("[data-workspace-grid]")).toHaveAttribute("data-arrangement", "stacked"));
  expect(screen.queryByRole("separator")).toBeNull();
  expect(document.querySelector("[data-workspace-pane=document]")).not.toHaveAttribute("style");
  const grip = screen.getByRole("button", { name: "문서 작업 패널 위치 이동" });
  grip.focus();
  fireEvent.keyDown(grip, { key: "ArrowDown" });
  await waitFor(() => expect(order()).toEqual(["sources", "document"]));
  expect(grip).toHaveFocus();
});

it("closes the earlier panel when a second panel of the same kind opens", async () => {
  function Ratings() {
    const [open, setOpen] = useState<string[]>([]);
    return (
      <>
        {["첫 답변", "둘째 답변"].map((title) => (
          <button key={title} type="button" onClick={() => setOpen((current) => [...current, title])}>{title}</button>
        ))}
        {open.map((title) => (
          <ChatDetailPanel key={title} pane="rating" title={title} closeLabel="닫기"
            onClose={() => setOpen((current) => current.filter((item) => item !== title))}>의견</ChatDetailPanel>
        ))}
      </>
    );
  }
  render(<Ratings />);
  fireEvent.click(screen.getByRole("button", { name: "첫 답변" }));
  fireEvent.click(screen.getByRole("button", { name: "둘째 답변" }));
  await waitFor(() => expect(screen.queryByRole("complementary", { name: "첫 답변" })).toBeNull());
  expect(screen.getAllByRole("complementary")).toHaveLength(1);
  expect(screen.getByRole("complementary", { name: "둘째 답변" })).toBeInTheDocument();
});

it("keeps the panel open when Escape is pressed on a held grip before the drag starts", async () => {
  render(<Harness />);
  await waitFor(() => expect(order()).toEqual(["document", "sources"]));
  const grip = screen.getByRole("button", { name: "문서 작업 패널 위치 이동" });
  grip.setPointerCapture = () => {};
  fireEvent.pointerDown(grip, { pointerId: 1, button: 0, clientX: 810, clientY: 10 });
  fireEvent.keyDown(grip, { key: "Escape" });
  expect(screen.getByRole("complementary", { name: "문서 작업" })).toBeInTheDocument();
  expect(grip).not.toHaveAttribute("data-pressed");
  fireEvent.keyDown(grip, { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("complementary", { name: "문서 작업" })).toBeNull());
});

it("widens a pane into the space a later pane has above its minimum", async () => {
  useWorkspaceViewStore.setState({ paneWidths: { document: 400 } });
  render(<Harness />);
  // 800px beside the chat: document 400 + sources 440 + 2 dividers leave sources at 398, 38px above its minimum.
  const divider = await screen.findByRole("separator", { name: "문서 작업 너비 조절" });
  expect(divider).toHaveAttribute("aria-valuenow", "400");
  expect(divider).toHaveAttribute("aria-valuemax", "438");
  divider.focus();
  fireEvent.keyDown(divider, { key: "End" });
  expect(useWorkspaceViewStore.getState().paneWidths).toEqual({ document: 438 });
  await waitFor(() => expect(screen.getByRole("separator", { name: "출처 너비 조절" })).toHaveAttribute("aria-valuenow", "360"));
});

it("describes the grip's keyboard controls", async () => {
  render(<Harness />);
  const grip = await screen.findByRole("button", { name: "출처 패널 위치 이동" });
  expect(grip).toHaveAccessibleDescription(/arrow keys|화살표 키/);
});

it("does not open a second panel of a kind while the first keeps unsaved work", async () => {
  function Documents() {
    const [open, setOpen] = useState<string[]>([]);
    return (
      <>
        {["첫 문서", "둘째 문서"].map((title) => (
          <button key={title} type="button" onClick={() => setOpen((current) => [...current, title])}>{title}</button>
        ))}
        {open.map((title) => (
          <ChatDetailPanel key={title} pane="document" title={title} closeLabel="닫기"
            onClose={() => {
              if (title === "첫 문서") return false;
              setOpen((current) => current.filter((item) => item !== title));
            }}>본문</ChatDetailPanel>
        ))}
      </>
    );
  }
  render(<Documents />);
  fireEvent.click(screen.getByRole("button", { name: "첫 문서" }));
  const second = screen.getByRole("button", { name: "둘째 문서" });
  second.focus();
  fireEvent.click(second);
  await waitFor(() => expect(screen.queryByRole("complementary", { name: "둘째 문서" })).toBeNull());
  expect(screen.getByRole("complementary", { name: "첫 문서" })).toBeInTheDocument();
});
