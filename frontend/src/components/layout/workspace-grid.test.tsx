import { act, fireEvent, render, screen } from "@testing-library/react";
import { useLayoutEffect, useState } from "react";
import { createPortal } from "react-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { useWorkspaceViewStore } from "@/stores/workspace-view-store";
import {
  useWorkspaceGrid,
  useWorkspaceGridHost,
  useWorkspaceLayout,
  workspaceArrangement,
  WorkspaceChatSlot,
  WorkspaceGridHost,
  WorkspaceLayoutProvider,
} from "./workspace-grid";

const frameSize = { width: 1440, height: 900 };
const observers = new Set<() => void>();

beforeEach(() => {
  Object.assign(frameSize, { width: 1440, height: 900 });
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(private readonly callback: () => void) {}
      observe() {
        observers.add(this.callback);
      }
      disconnect() {
        observers.delete(this.callback);
      }
    },
  );
  for (const key of ["clientWidth", "clientHeight"] as const) {
    Object.defineProperty(HTMLElement.prototype, key, {
      configurable: true,
      get(this: HTMLElement) {
        if (this.dataset.testid !== "frame") return 0;
        return key === "clientWidth" ? frameSize.width : frameSize.height;
      },
    });
  }
});

afterEach(() => {
  vi.unstubAllGlobals();
  observers.clear();
  useWorkspaceViewStore.setState({ uiScale: 100 });
});

function resize(width: number, height: number) {
  Object.assign(frameSize, { width, height });
  act(() => observers.forEach((callback) => callback()));
}

function Panel({ opened }: { opened: boolean }) {
  const host = useWorkspaceGridHost();
  const { showWork } = useWorkspaceLayout();
  const [draft, setDraft] = useState("");
  useLayoutEffect(() => {
    if (opened) showWork();
  }, [opened, showWork]);
  return host && createPortal(
    <input aria-label="Panel draft" value={draft} onChange={(event) => setDraft(event.target.value)} />,
    host,
  );
}

function State() {
  const { arrangement, front, toolsOpen, setFront } = useWorkspaceLayout();
  return <button type="button" data-testid="state" onClick={() => setFront("chat")}>{`${arrangement}:${front}:${toolsOpen}`}</button>;
}

function Harness() {
  const [frame, setFrame] = useState<HTMLDivElement | null>(null);
  const [slot, setSlot] = useState<HTMLDivElement | null>(null);
  const [panel, setPanel] = useState<"user" | "automatic" | null>(null);
  const { host, layout } = useWorkspaceGrid(frame, slot, "tools");
  return (
    <WorkspaceGridHost.Provider value={host}>
      <WorkspaceLayoutProvider value={layout}>
        <div ref={setFrame} data-testid="frame">
          <section data-testid="chat"><WorkspaceChatSlot /></section>
          <div ref={setSlot} data-testid="slot" />
        </div>
        <button type="button" onClick={() => setPanel("user")}>Open panel</button>
        <button type="button" onClick={() => setPanel("automatic")}>Show reminder</button>
        {panel && <Panel opened={panel === "user"} />}
        <State />
      </WorkspaceLayoutProvider>
    </WorkspaceGridHost.Provider>
  );
}

it("chooses side by side, stacked or one-at-a-time from the frame size and interface size", () => {
  expect(workspaceArrangement(1440, 900, 1, true)).toBe("side");
  expect(workspaceArrangement(1024, 768, 1, true)).toBe("side");
  expect(workspaceArrangement(720, 520, 1, true)).toBe("stacked");
  expect(workspaceArrangement(1024, 768, 1.25, true)).toBe("stacked");
  expect(workspaceArrangement(720, 520, 1.25, true)).toBe("focus");
  expect(workspaceArrangement(1440, 900, 2, true)).toBe("focus");
  expect(workspaceArrangement(720, 400, 1, false)).toBe("stacked");
  expect(workspaceArrangement(0, 0, 1, true)).toBe("side");
});

it("leaves chat in front when a panel opens by itself", async () => {
  render(<Harness />);
  useWorkspaceViewStore.setState({ uiScale: 125 });
  resize(720, 520);
  fireEvent.click(screen.getByRole("button", { name: "Show reminder" }));
  await vi.waitFor(() => expect(screen.getByTestId("state")).toHaveTextContent("focus:chat:true"));
});

it("moves the open work between the frame and the chat without losing its input", async () => {
  render(<Harness />);
  const grid = () => document.querySelector("[data-workspace-grid]")!;
  expect(grid().parentElement).toBe(screen.getByTestId("slot"));
  fireEvent.click(screen.getByRole("button", { name: "Open panel" }));
  const draft = screen.getByRole("textbox", { name: "Panel draft" });
  fireEvent.change(draft, { target: { value: "B4 checked" } });
  await vi.waitFor(() => expect(screen.getByTestId("state")).toHaveTextContent("side:work:true"));

  resize(720, 520);
  expect(screen.getByTestId("state")).toHaveTextContent("stacked:work:true");
  expect(grid().parentElement).toHaveAttribute("data-workspace-chat-slot");
  expect(screen.getByRole("textbox", { name: "Panel draft" })).toHaveValue("B4 checked");

  useWorkspaceViewStore.setState({ uiScale: 125 });
  resize(720, 520);
  expect(screen.getByTestId("state")).toHaveTextContent("focus:work:true");
  fireEvent.click(screen.getByTestId("state"));
  expect(screen.getByTestId("state")).toHaveTextContent("focus:chat:true");

  useWorkspaceViewStore.setState({ uiScale: 100 });
  resize(1440, 900);
  expect(grid().parentElement).toBe(screen.getByTestId("slot"));
  expect(screen.getByRole("textbox", { name: "Panel draft" })).toHaveValue("B4 checked");
});
