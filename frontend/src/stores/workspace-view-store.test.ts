import { afterEach, expect, it, vi } from "vitest";

const storageKey = "pooka.workspace-view.v1.";
afterEach(() => {
  vi.unstubAllGlobals();
  vi.resetModules();
  localStorage.clear();
});

it("keeps an existing web layout when the reading-width preference is missing", async () => {
  localStorage.setItem(storageKey + "density", "compact");
  localStorage.setItem(storageKey + "roomWidth", "wide");
  localStorage.setItem("theme-storage", JSON.stringify({ state: { theme: "dark" } }));
  const { initializeWorkspaceView, useWorkspaceViewStore } = await import("./workspace-view-store");
  await initializeWorkspaceView();
  expect(useWorkspaceViewStore.getState()).toMatchObject({
    ready: true,
    density: "compact",
    roomWidth: "wide",
    readingWidth: "standard",
    theme: "dark",
    uiScale: "100",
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
  const { initializeWorkspaceView, useWorkspaceViewStore, workspaceViewDefaults } =
    await import("./workspace-view-store");
  await initializeWorkspaceView();
  const { setView, retrySave } = useWorkspaceViewStore.getState();
  setView({ density: "comfortable", chatFont: "systemSerif" });
  setView({ readingWidth: "full", uiScale: "125" });
  expect(setWorkspaceView.mock.lastCall).toEqual([
    {
      ...workspaceViewDefaults,
      density: "comfortable",
      chatFont: "systemSerif",
      readingWidth: "full",
      uiScale: "125",
    },
  ]);
  failFirst(new Error("Earlier save failed"));
  await Promise.resolve();
  expect(useWorkspaceViewStore.getState().error).toBe(false);
  setView({ theme: "dark" });
  await vi.waitFor(() => expect(useWorkspaceViewStore.getState().error).toBe(true));
  setWorkspaceView.mockResolvedValueOnce(undefined);
  retrySave();
  expect(setWorkspaceView.mock.lastCall?.[0]).toMatchObject({ theme: "dark", uiScale: "125" });
  expect(useWorkspaceViewStore.getState().error).toBe(false);
  expect(window.localStorage.getItem(storageKey + "density")).toBeNull();
});

it("moves a same-origin legacy desktop theme into its existing profile", async () => {
  localStorage.setItem("theme-storage", JSON.stringify({ state: { theme: "dark" } }));
  const write = vi.fn().mockResolvedValue(undefined);
  vi.stubGlobal("agentKitDesktop", {
    getWorkspaceView: async () => ({ roomWidth: "wide" }),
    setWorkspaceView: write,
  });
  const { initializeWorkspaceView, useWorkspaceViewStore, workspaceViewDefaults } =
    await import("./workspace-view-store");
  await initializeWorkspaceView();
  expect(write).toHaveBeenCalledWith({ ...workspaceViewDefaults, roomWidth: "wide", theme: "dark" });
  expect(useWorkspaceViewStore.getState()).toMatchObject({ error: false, ready: true, theme: "dark" });
});
