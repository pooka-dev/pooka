import { renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { useWorkspaceViewStore } from "@/stores/workspace-view-store";
import { useStackedWorkspaceTools } from "./workspace-grid";

beforeEach(() => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(private readonly callback: () => void) {}
      observe() {
        this.callback();
      }
      disconnect() {}
    },
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
  useWorkspaceViewStore.setState({ uiScale: 100 });
});

function frame(width: number) {
  const element = document.createElement("div");
  Object.defineProperty(element, "clientWidth", { value: width });
  return element;
}

it("stacks the work grid below chat when chat and a work panel no longer fit side by side", () => {
  const stacked = (width: number, uiScale: number) => {
    useWorkspaceViewStore.setState({ uiScale });
    return renderHook(() => useStackedWorkspaceTools(frame(width))).result.current;
  };
  expect(stacked(1440, 100)).toBe(false);
  expect(stacked(1024, 100)).toBe(false);
  expect(stacked(720, 100)).toBe(true);
  expect(stacked(1024, 125)).toBe(true);
  expect(stacked(1440, 125)).toBe(false);
});
