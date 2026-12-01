import { describe, expect, it } from "vitest";
import { workspaceViewDefaults as defaults } from "@/stores/workspace-view-store";
import { fitWorkspacePanels } from "./workspace-panels";

const all = { rooms: true, preview: true, files: true };

describe("workspace panel layout", () => {
  it.each([
    [1800, true, true, true],
    [1195, true, true, true],
    [1194, true, true, false],
    [1002, true, true, false],
    [1001, true, false, false],
    [720, false, false, false],
  ])("preserves the chat and prioritizes preview at %ipx", (width, rooms, preview, files) => {
    const layout = fitWorkspacePanels(width, 1, defaults, all);
    expect(layout).toMatchObject({ rooms, preview, files });
    const docked = Object.values(layout.fitted).reduce((sum, value) => sum + value, 0);
    expect(layout.contentWidth - docked).toBeGreaterThanOrEqual(480);
  });

  it("reserves the scaled minimum and reads the original preferences on growth", () => {
    expect(fitWorkspacePanels(1320, 1.25, defaults, all)).toMatchObject({
      rooms: true, preview: true, files: false,
    });
    expect(fitWorkspacePanels(720, 2, defaults, all)).toMatchObject({
      compact: true, rooms: false, preview: false, files: false,
    });
    expect(fitWorkspacePanels(720, 0.7, defaults, all, true)).toMatchObject({
      compact: false, rooms: true, preview: true,
    });
    expect(fitWorkspacePanels(1800, 1, defaults, all).fitted).toEqual({
      roomWidth: 240, previewWidth: 640, filesWidth: 232,
    });
  });

  it("uses the right edge for the work files when no preview is requested", () => {
    const requested = { ...all, preview: false };
    expect(fitWorkspacePanels(834, 1, defaults, requested)).toMatchObject({
      preview: false, files: true, fitted: { filesWidth: 192 },
    });
    expect(fitWorkspacePanels(833, 1, defaults, requested).files).toBe(false);
  });

  it("keeps native window controls and room actions clear at 70 percent", () => {
    const layout = fitWorkspacePanels(740, 0.7, { ...defaults, roomWidth: 160 }, all, true);
    expect(layout.fitted.roomWidth).toBeCloseTo(127.6);
    expect(layout.minimum.roomWidth).toBe(layout.fitted.roomWidth);
  });
});
