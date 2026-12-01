import { afterEach, expect, it, vi } from "vitest";
import { useFilePreviewStore } from "./file-preview-store";

afterEach(() => useFilePreviewStore.setState(useFilePreviewStore.getInitialState(), true));

it.each(["preview", "workbench"] as const)("only discards the %s editor when it is closed", (scope) => {
  const state = useFilePreviewStore.getState();
  const confirm = vi.fn();
  state.setDirty(true);
  state.setWorkbenchDirty(true);
  state.guard(confirm, undefined, scope);
  expect(confirm).not.toHaveBeenCalled();
  state.discard();
  expect(confirm).toHaveBeenCalledOnce();
  expect(useFilePreviewStore.getState()).toMatchObject({
    dirty: true,
    previewDirty: scope === "workbench",
    workbenchDirty: scope === "preview",
    previewGeneration: Number(scope === "preview"),
    workbenchGeneration: Number(scope === "workbench"),
  });
});
