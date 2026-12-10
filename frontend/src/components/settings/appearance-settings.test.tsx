import { fireEvent, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, expect, it, vi } from "vitest";
import { useWorkspaceViewStore, workspaceViewDefaults } from "@/stores/workspace-view-store";
import messages from "../../../messages/en.json";
import { AppearanceSettings } from "./appearance-settings";

afterEach(() => {
  localStorage.clear();
  vi.unstubAllGlobals();
  useWorkspaceViewStore.setState({ ...workspaceViewDefaults, ready: false });
});

it("restores the default work grid pane order and widths with the interface defaults", () => {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: false, media: query, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {},
  }));
  useWorkspaceViewStore.setState({
    ...workspaceViewDefaults,
    ready: true,
    paneOrder: ["sources", "document"],
    paneWidths: { document: 720 },
  });
  render(
    <NextIntlClientProvider locale="en" messages={{ appearance: messages.appearance }}>
      <AppearanceSettings />
    </NextIntlClientProvider>,
  );
  const reset = screen.getByRole("button", { name: "Restore interface defaults" });
  expect(reset).toBeEnabled();
  fireEvent.click(reset);
  expect(useWorkspaceViewStore.getState()).toMatchObject({ paneOrder: [], paneWidths: {} });
  expect(reset).toBeDisabled();
});
