import { afterEach, expect, it, vi } from "vitest";

const storageKey = "pooka.workspace-view.v1.";
afterEach(() => {
  vi.unstubAllGlobals();
  vi.resetModules();
  for (const key of ["roomWidth", "density", "readingWidth"])
    localStorage.removeItem(storageKey + key);
});

it("keeps an existing web layout when the reading-width preference is missing", async () => {
  localStorage.setItem(storageKey + "density", "compact");
  localStorage.setItem(storageKey + "roomWidth", "wide");
  const { initializeWorkspaceView, useWorkspaceViewStore } = await import("./workspace-view-store");
  await initializeWorkspaceView();
  expect(useWorkspaceViewStore.getState()).toMatchObject({
    ready: true,
    density: "compact",
    roomWidth: "wide",
    readingWidth: "standard",
  });
  // A second tab changes the density before its storage event arrives.
  localStorage.setItem(storageKey + "density", "comfortable");
  useWorkspaceViewStore.getState().setView({ readingWidth: "focused" });
  expect(useWorkspaceViewStore.getState()).toMatchObject({
    density: "comfortable",
    roomWidth: "wide",
    readingWidth: "focused",
  });
  localStorage.setItem(storageKey + "roomWidth", "narrow");
  window.dispatchEvent(new StorageEvent("storage", { key: storageKey + "roomWidth" }));
  expect(useWorkspaceViewStore.getState().roomWidth).toBe("narrow");
});

it("keeps the newest native choice when an earlier save reports an error late", async () => {
  let failFirst!: (err: Error) => void;
  const setWorkspaceView = vi
    .fn()
    .mockImplementationOnce(
      () =>
        new Promise<void>((_, reject) => {
          failFirst = reject;
        }),
    )
    .mockResolvedValueOnce(undefined)
    .mockRejectedValueOnce(new Error("Storage is read-only"));
  vi.stubGlobal("agentKitDesktop", {
    getWorkspaceView: async () => ({
      density: "standard",
      roomWidth: "standard",
      readingWidth: "standard",
    }),
    setWorkspaceView,
  });
  const { initializeWorkspaceView, useWorkspaceViewStore } = await import("./workspace-view-store");
  await initializeWorkspaceView();
  const { setView, resetView } = useWorkspaceViewStore.getState();
  setView({ density: "comfortable" });
  setView({ readingWidth: "full" });
  expect(setWorkspaceView.mock.lastCall).toEqual([
    {
      density: "comfortable",
      roomWidth: "standard",
      readingWidth: "full",
    },
  ]);
  failFirst(new Error("Earlier save failed"));
  await Promise.resolve();
  expect(useWorkspaceViewStore.getState().error).toBe(false);
  resetView();
  await vi.waitFor(() => expect(useWorkspaceViewStore.getState().error).toBe(true));
  expect(window.localStorage.getItem(storageKey + "density")).toBeNull();
});
