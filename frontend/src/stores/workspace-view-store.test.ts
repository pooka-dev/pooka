import { afterEach, expect, it, vi } from "vitest";

const storageKey = "pooka.workspace-view.v1.";
// Profiles saved before the smaller text defaults keep the chat and composer sizes they showed.
const earlier = { chatSize: 13, composerSize: 12 };
afterEach(() => {
  vi.unstubAllGlobals();
  vi.resetModules();
  localStorage.clear();
});

it("keeps an existing web layout when the reading-width preference is missing", async () => {
  localStorage.setItem(storageKey + "density", "compact");
  localStorage.setItem(storageKey + "roomWidth", "wide");
  localStorage.setItem(storageKey + "chatFont", "systemSerif");
  localStorage.setItem("theme-storage", JSON.stringify({ state: { theme: "dark" } }));
  const { initializeWorkspaceView, useWorkspaceViewStore } = await import("./workspace-view-store");
  await initializeWorkspaceView();
  expect(useWorkspaceViewStore.getState()).toMatchObject({
    ready: true,
    density: 28,
    roomWidth: 288,
    readingWidth: 960,
    theme: "dark",
    uiScale: 100,
    chatFont: "systemSerif",
    composerFont: "app",
    ...earlier,
  });
  // A second tab changes the density before its storage event arrives.
  localStorage.setItem(storageKey + "density", "comfortable");
  useWorkspaceViewStore.getState().setView({ readingWidth: 735, composerFont: "Apple SD Gothic Neo" });
  expect(useWorkspaceViewStore.getState()).toMatchObject({
    density: 40,
    roomWidth: 288,
    readingWidth: 735,
  });
  const key = "pooka.workspace-view.v2";
  const stored = JSON.parse(localStorage.getItem(key)!);
  expect(stored).toMatchObject({ density: 40, readingWidth: 735, chatFont: "systemSerif", composerFont: "Apple SD Gothic Neo" });
  localStorage.setItem(key, JSON.stringify({ ...stored, roomWidth: 201 }));
  window.dispatchEvent(new StorageEvent("storage", { key }));
  expect(useWorkspaceViewStore.getState().roomWidth).toBe(201);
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
      readingWidth: 960,
    }),
    setWorkspaceView,
  });
  const { initializeWorkspaceView, useWorkspaceViewStore, workspaceViewDefaults } =
    await import("./workspace-view-store");
  await initializeWorkspaceView();
  const { setView, retrySave } = useWorkspaceViewStore.getState();
  setView({ density: 40, chatFont: "systemSerif" });
  setView({ readingFullWidth: true, uiScale: 123 });
  expect(setWorkspaceView.mock.lastCall).toEqual([
    {
      ...workspaceViewDefaults,
      ...earlier,
      density: 40,
      chatFont: "systemSerif",
      readingFullWidth: true,
      uiScale: 123,
    },
  ]);
  failFirst(new Error("Earlier save failed"));
  await Promise.resolve();
  expect(useWorkspaceViewStore.getState().error).toBe(false);
  setView({ theme: "dark" });
  await vi.waitFor(() => expect(useWorkspaceViewStore.getState().error).toBe(true));
  setWorkspaceView.mockResolvedValueOnce(undefined);
  retrySave();
  expect(setWorkspaceView.mock.lastCall?.[0]).toMatchObject({ theme: "dark", uiScale: 123 });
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
  expect(write).toHaveBeenCalledWith({ ...workspaceViewDefaults, ...earlier, roomWidth: 288, theme: "dark" });
  expect(useWorkspaceViewStore.getState()).toMatchObject({ error: false, ready: true, theme: "dark" });
});

it("starts a new web profile with the smaller text defaults and derives a missing composer size", async () => {
  const first = await import("./workspace-view-store");
  await first.initializeWorkspaceView();
  expect(first.useWorkspaceViewStore.getState()).toMatchObject({
    chatSize: 12, composerSize: 11, roomListSize: 12, panelSize: 12, statusSize: 12,
  });
  vi.resetModules();
  localStorage.setItem("pooka.workspace-view.v2", JSON.stringify({ chatSize: 18, theme: "dark" }));
  const second = await import("./workspace-view-store");
  await second.initializeWorkspaceView();
  expect(second.useWorkspaceViewStore.getState()).toMatchObject({ chatSize: 18, composerSize: 12, theme: "dark" });
});

it("keeps a saved composer size apart from the chat size", async () => {
  localStorage.setItem("pooka.workspace-view.v2", JSON.stringify({ chatSize: 18, composerSize: 16, roomListSize: 14 }));
  const { initializeWorkspaceView, useWorkspaceViewStore } = await import("./workspace-view-store");
  await initializeWorkspaceView();
  expect(useWorkspaceViewStore.getState()).toMatchObject({ chatSize: 18, composerSize: 16, roomListSize: 14 });
});

it("does not write defaults when native JSON fails to load", async () => {
  const read = vi.fn().mockRejectedValueOnce(new Error("Cannot read JSON"))
    .mockResolvedValueOnce({ roomWidth: 287, uiFont: "Helvetica Neue", theme: "dark" });
  const write = vi.fn().mockResolvedValue(undefined);
  vi.stubGlobal("agentKitDesktop", { getWorkspaceView: read, setWorkspaceView: write });
  const { initializeWorkspaceView, useWorkspaceViewStore } = await import("./workspace-view-store");
  await initializeWorkspaceView();
  expect(useWorkspaceViewStore.getState()).toMatchObject({ ready: false, loadError: true });
  useWorkspaceViewStore.getState().setView({ roomWidth: 333 });
  useWorkspaceViewStore.getState().retrySave();
  expect(write).not.toHaveBeenCalled();
  await initializeWorkspaceView();
  expect(useWorkspaceViewStore.getState()).toMatchObject({
    ready: true, loadError: false, roomWidth: 287, uiFont: "Helvetica Neue",
  });
  expect(write).not.toHaveBeenCalled();
});
