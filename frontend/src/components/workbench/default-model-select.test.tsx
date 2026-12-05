import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { apiClient } from "@/lib/api-client";
import { DefaultModelSelect } from "./default-model-select";
import type { RuntimeInfo } from "./shared";

afterEach(() => vi.restoreAllMocks());

const model = (id: string) => ({ id, label: id, efforts: ["medium" as const], default_effort: "medium" as const, default: false });

function openai(overrides: Partial<RuntimeInfo> = {}): RuntimeInfo {
  return {
    id: "openai",
    label: "OpenAI API",
    installed: true,
    auth: "configured",
    protocol: "ready",
    protected: false,
    available: true,
    location: "external",
    install_url: "https://platform.openai.com/api-keys",
    detail: "연결됨",
    model: "gpt-6.0",
    models: [model("gpt-6.0"), model("gpt-5.6-sol")],
    ...overrides,
  };
}

function show(runtime: RuntimeInfo) {
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(
    <QueryClientProvider client={client}>
      <DefaultModelSelect runtime={runtime} />
    </QueryClientProvider>,
  );
  return { invalidate };
}

it("starts on the automatic newest model and saves a chosen default", async () => {
  const put = vi.spyOn(apiClient, "put").mockResolvedValue(null);
  const { invalidate } = show(openai());
  const select = screen.getByRole("combobox", { name: "기본 모델" });
  expect(select).toHaveValue("");
  expect(screen.getByRole("option", { name: "자동 · gpt-6.0" })).toBeInTheDocument();

  fireEvent.change(select, { target: { value: "gpt-5.6-sol" } });
  await waitFor(() => expect(put).toHaveBeenCalledWith("/workbench/runtime/default-models/openai", { model: "gpt-5.6-sol" }));
  await waitFor(() => expect(invalidate).toHaveBeenCalled());
});

it("goes back to automatic, and says when a saved choice is no longer offered", async () => {
  const put = vi.spyOn(apiClient, "put").mockResolvedValue(null);
  show(openai({ saved_model: "gpt-4.9", model: "gpt-6.0" }));
  const select = screen.getByRole("combobox", { name: "기본 모델" });
  expect(select).toHaveValue("");
  expect(screen.getByText(/gpt-4.9을\(를\) 이 실행기에서 찾을 수 없어/)).toBeInTheDocument();

  fireEvent.change(select, { target: { value: "" } });
  await waitFor(() => expect(put).toHaveBeenCalledWith("/workbench/runtime/default-models/openai", { model: null }));
});

it("is hidden until the runner is ready and reports models", () => {
  const { container } = render(
    <QueryClientProvider client={new QueryClient()}>
      <DefaultModelSelect runtime={openai({ available: false })} />
    </QueryClientProvider>,
  );
  expect(container).toBeEmptyDOMElement();
});
