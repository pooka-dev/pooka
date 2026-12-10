import { describe, expect, it } from "vitest";
import { workspaceViewDefaults as defaults } from "@/stores/workspace-view-store";
import { dockPaneOrder } from "@/components/chat/workspace-panels";
import {
  arrangePaneNodes,
  fitGridPanes,
  orderPanes,
  paneRange,
  paneWidthChange,
  reorderPanes,
} from "./workspace-panes";

const view = { paneWidths: {}, previewWidth: defaults.previewWidth, filesWidth: defaults.filesWidth };

describe("work grid pane widths", () => {
  it("gives every pane kind a minimum and maximum width; preview and files use their dock ranges", () => {
    expect(paneRange("document")).toEqual({ min: 360, max: 960, default: 560 });
    expect(paneRange("sources")).toEqual({ min: 360, max: 720, default: 440 });
    expect(paneRange("preview")).toMatchObject({ min: 360, max: 760, default: 640 });
    expect(paneRange("files")).toMatchObject({ min: 192, max: 360, default: 232 });
  });

  it("clamps saved widths into the pane range before saving", () => {
    expect(paneWidthChange(view, "document", 2000)).toEqual({ paneWidths: { document: 960 } });
    expect(paneWidthChange({ ...view, paneWidths: { share: 500 } }, "sources", 10.4))
      .toEqual({ paneWidths: { share: 500, sources: 360 } });
    expect(paneWidthChange(view, "preview", 400.6)).toEqual({ previewWidth: 401 });
    expect(paneWidthChange(view, "files", 999)).toEqual({ filesWidth: 360 });
  });

  it("keeps saved widths that fit and leaves the rest as slack", () => {
    const fit = fitGridPanes(1200, 1, ["document", "sources"], { ...view, paneWidths: { document: 600 } });
    expect(Object.fromEntries(fit.widths)).toEqual({ document: 600, sources: 440 });
    expect(fit.total).toBe(1042);
    expect(fit.slack).toBe(158);
  });

  it("shrinks the last panes first, never below their minimum, at the interface size", () => {
    const fit = fitGridPanes(900, 1, ["document", "sources"], view);
    expect(Object.fromEntries(fit.widths)).toEqual({ document: 538, sources: 360 });
    expect(fit.total).toBe(900);
    const tight = fitGridPanes(500, 1.25, ["document", "sources"], view);
    expect(Object.fromEntries(tight.widths)).toEqual({ document: 450, sources: 450 });
    expect(tight.slack).toBe(0);
  });
});

describe("work grid pane order", () => {
  it("moves a visible pane and keeps closed panes in their saved place", () => {
    expect(reorderPanes([], ["document", "sources", "attention"], "document", 2))
      .toEqual(["sources", "attention", "document"]);
    expect(reorderPanes(["search", "document", "share", "sources"], ["document", "sources"], "sources", 0))
      .toEqual(["search", "sources", "share", "document"]);
    expect(reorderPanes(["document"], ["document", "cliOutput"], "cliOutput", 0))
      .toEqual(["cliOutput", "document"]);
    expect(reorderPanes(["document"], ["document"], "sources", 0)).toEqual(["document"]);
  });

  it("orders saved panes first and keeps the opening order of new panes", () => {
    const items = ["share", "sources", "document", "rating"] as const;
    expect(orderPanes(items, (kind) => kind, ["document", "share"])).toEqual(["document", "share", "sources", "rating"]);
  });

  it("puts the preview first or last in the dock from the saved order", () => {
    expect(dockPaneOrder([])).toEqual(["previewWidth", "filesWidth"]);
    expect(dockPaneOrder(["document", "files", "preview"])).toEqual(["filesWidth", "previewWidth"]);
    expect(dockPaneOrder(["files"])).toEqual(["filesWidth", "previewWidth"]);
    expect(dockPaneOrder(["preview", "files"])).toEqual(["previewWidth", "filesWidth"]);
  });

  it("reorders grid nodes in place and keeps focus in a moved pane", () => {
    const host = document.createElement("div");
    document.body.append(host);
    for (const kind of ["sources", "document"]) {
      const pane = document.createElement("div");
      pane.dataset.workspacePane = kind;
      pane.append(Object.assign(document.createElement("button"), { textContent: kind }));
      host.append(pane);
    }
    host.querySelector<HTMLButtonElement>("[data-workspace-pane=document] button")!.focus();
    arrangePaneNodes(host, ["document", "sources"]);
    expect(Array.from(host.children, (child) => (child as HTMLElement).dataset.workspacePane))
      .toEqual(["document", "sources"]);
    expect(document.activeElement).toHaveTextContent("document");
    host.remove();
  });
});
