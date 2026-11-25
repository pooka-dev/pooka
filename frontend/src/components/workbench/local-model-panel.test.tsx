import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { apiClient } from "@/lib/api-client";
import { LocalModelPanel } from "./local-model-panel";

afterEach(() => vi.restoreAllMocks());
it("saves a selected installed model and invalidates old candidates when the endpoint changes", async () => {
  const base_url = "http://127.0.0.1:11434/v1";
  vi.spyOn(apiClient, "get").mockResolvedValue({ base_url, model: "" });
  const probe = vi.spyOn(apiClient, "post").mockResolvedValue({ base_url, models: ["ko-small"] });
  const save = vi.spyOn(apiClient, "put").mockResolvedValue({ base_url, model: "ko-small" });
  const refreshDoctor = vi.fn().mockResolvedValue(undefined);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <LocalModelPanel refreshDoctor={refreshDoctor} />
    </QueryClientProvider>,
  );
  const input = await screen.findByDisplayValue(base_url);
  fireEvent.click(screen.getByRole("button", { name: "설치된 모델 조회" }));
  const select = await screen.findByRole("combobox");
  expect(probe).toHaveBeenCalledWith("/workbench/runtime/local-model/probe", { base_url });
  expect(screen.getByRole("button", { name: "로컬 모델 저장" })).toBeDisabled();
  fireEvent.change(input, { target: { value: "http://127.0.0.1:1234/v1" } });
  expect(select).not.toBeInTheDocument();
  fireEvent.change(input, { target: { value: base_url } });
  fireEvent.click(screen.getByRole("button", { name: "설치된 모델 조회" }));
  fireEvent.change(await screen.findByRole("combobox"), { target: { value: "ko-small" } });
  fireEvent.click(screen.getByRole("button", { name: "로컬 모델 저장" }));
  await screen.findByText("로컬 모델을 저장했습니다.");
  expect(save).toHaveBeenCalledTimes(1);
  expect(save).toHaveBeenCalledWith("/workbench/runtime/local-model", {
    base_url,
    model: "ko-small",
  });
  expect(refreshDoctor).toHaveBeenCalledTimes(1);
});
