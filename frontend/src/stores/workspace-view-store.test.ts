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
    uiFont: "systemSerif",
    baseSize: 13,
  });
  // A second tab changes the density before its storage event arrives.
  localStorage.setItem(storageKey + "density", "comfortable");
  useWorkspaceViewStore.getState().setView({ readingWidth: 735, uiFont: "Apple SD Gothic Neo" });
  expect(useWorkspaceViewStore.getState()).toMatchObject({
    density: 40,
    roomWidth: 288,
    readingWidth: 735,
  });
  const key = "pooka.workspace-view.v3";
  const stored = JSON.parse(localStorage.getItem(key)!);
  expect(stored).toMatchObject({ density: 40, readingWidth: 735, uiFont: "Apple SD Gothic Neo" });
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
  setView({ density: 40, uiFont: "systemSerif" });
  setView({ readingFullWidth: true, uiScale: 123 });
  expect(setWorkspaceView.mock.lastCall).toEqual([
    {
      ...workspaceViewDefaults,
      density: 40,
      uiFont: "systemSerif",
      readingFullWidth: true,
      uiScale: 123,
      baseSize: 13,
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
  expect(write).toHaveBeenCalledWith({ ...workspaceViewDefaults, roomWidth: 288, theme: "dark", baseSize: 13 });
  expect(useWorkspaceViewStore.getState()).toMatchObject({ error: false, ready: true, theme: "dark" });
});

it("starts a new web profile at 12px base size and migrates legacy chatSize and chatFont", async () => {
  const first = await import("./workspace-view-store");
  await first.initializeWorkspaceView();
  expect(first.useWorkspaceViewStore.getState()).toMatchObject({
    baseSize: 12,
    uiFont: "app",
  });
  vi.resetModules();
  localStorage.setItem("pooka.workspace-view.v2", JSON.stringify({ chatSize: 18, chatFont: "systemSerif", theme: "dark" }));
  const second = await import("./workspace-view-store");
  await second.initializeWorkspaceView();
  expect(second.useWorkspaceViewStore.getState()).toMatchObject({ baseSize: 18, uiFont: "systemSerif", theme: "dark" });
});

it("keeps the 13px chat of a legacy web profile saved before text size settings", async () => {
  localStorage.setItem(storageKey + "density", "40");
  const { initializeWorkspaceView, useWorkspaceViewStore } = await import("./workspace-view-store");
  await initializeWorkspaceView();
  expect(useWorkspaceViewStore.getState()).toMatchObject({ density: 40, baseSize: 13 });
});

it("prefers a saved base size over legacy chatSize and clamps out-of-range legacy chat sizes with uiScale compensation", async () => {
  localStorage.setItem("pooka.workspace-view.v2", JSON.stringify({ baseSize: 14, chatSize: 28 }));
  const first = await import("./workspace-view-store");
  await first.initializeWorkspaceView();
  expect(first.useWorkspaceViewStore.getState()).toMatchObject({ baseSize: 14, uiScale: 100 });

  vi.resetModules();
  localStorage.setItem("pooka.workspace-view.v2", JSON.stringify({ chatSize: 28, uiScale: 100 }));
  const second = await import("./workspace-view-store");
  await second.initializeWorkspaceView();
  expect(second.useWorkspaceViewStore.getState()).toMatchObject({ baseSize: 20, uiScale: 140 });

  vi.resetModules();
  localStorage.setItem("pooka.workspace-view.v2", JSON.stringify({ chatSize: 10 }));
  const third = await import("./workspace-view-store");
  await third.initializeWorkspaceView();
  expect(third.useWorkspaceViewStore.getState()).toMatchObject({ baseSize: 11, uiScale: 100 });
});

it("treats an empty native response as a new 12px profile and clamps out-of-range setView baseSize", async () => {
  const write = vi.fn().mockResolvedValue(undefined);
  vi.stubGlobal("agentKitDesktop", {
    getWorkspaceView: async () => ({}),
    setWorkspaceView: write,
  });
  const { initializeWorkspaceView, useWorkspaceViewStore } = await import("./workspace-view-store");
  await initializeWorkspaceView();
  expect(useWorkspaceViewStore.getState()).toMatchObject({ ready: true, baseSize: 12 });
  useWorkspaceViewStore.getState().setView({ baseSize: 25 });
  expect(useWorkspaceViewStore.getState().baseSize).toBe(20);
  useWorkspaceViewStore.getState().setView({ baseSize: Number.NaN });
  expect(useWorkspaceViewStore.getState().baseSize).toBe(12);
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

it("reads a v2 web profile without pane settings and saves pane order and widths under v3", async () => {
  const previous = JSON.stringify({ roomWidth: 300, theme: "dark", baseSize: 12 });
  localStorage.setItem("pooka.workspace-view.v2", previous);
  const { initializeWorkspaceView, useWorkspaceViewStore } = await import("./workspace-view-store");
  await initializeWorkspaceView();
  expect(useWorkspaceViewStore.getState()).toMatchObject({ roomWidth: 300, theme: "dark", paneOrder: [], paneWidths: {} });
  useWorkspaceViewStore.getState().setView({ paneOrder: ["document", "files"], paneWidths: { document: 9999, share: 400 } });
  const stored = JSON.parse(localStorage.getItem("pooka.workspace-view.v3")!);
  expect(stored).toMatchObject({ roomWidth: 300, paneOrder: ["document", "files"], paneWidths: { document: 960, share: 400 } });
  expect(localStorage.getItem("pooka.workspace-view.v2")).toBe(previous);
});
