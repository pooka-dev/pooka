import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { DocumentToolList } from "@/api/document-tools";
import { apiClient } from "@/lib/api-client";
import { DocumentToolSettings } from "./document-tool-settings";

afterEach(() => vi.restoreAllMocks());

const tools: DocumentToolList = {
  total: 3,
  items: [
    { id: "officecli", label: "OfficeCLI", state: "ready", enabled: true, installed: true, version: "1.0.163", setting: "OFFICE_TOOLS_ENABLED", install_target: "make officecli" },
    { id: "kordoc", label: "kordoc", state: "missing", enabled: true, installed: false, version: null, setting: "KORDOC_ENABLED", install_target: "make kordoc" },
    { id: "archify", label: "Archify", state: "disabled", enabled: false, installed: true, version: "0.4.0", setting: "ARCHIFY_ENABLED", install_target: "make archify" },
  ],
};

it("shows each document tool's state, version and what to do next", async () => {
  const get = vi.spyOn(apiClient, "get").mockResolvedValue(tools);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <DocumentToolSettings />
    </QueryClientProvider>,
  );

  const office = await screen.findByTestId("document-tool-officecli");
  expect(get).toHaveBeenCalledWith("/workbench/runtime/document-tools", expect.anything());
  expect(within(office).getByText("사용 가능")).toBeInTheDocument();
  expect(within(office).getByText("버전 1.0.163")).toBeInTheDocument();
  const hwp = screen.getByTestId("document-tool-kordoc");
  expect(within(hwp).getByText("찾을 수 없음")).toBeInTheDocument();
  expect(within(hwp).getByText("make kordoc")).toBeInTheDocument();
  const archify = screen.getByTestId("document-tool-archify");
  expect(within(archify).getByText("꺼짐")).toBeInTheDocument();
  expect(archify).toHaveTextContent("ARCHIFY_ENABLED");
});
