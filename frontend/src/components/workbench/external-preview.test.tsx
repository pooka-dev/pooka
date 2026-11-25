import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { apiClient } from "@/lib/api-client";
import { ExternalPreview } from "./external-preview";
import type { RuntimeInfo } from "./shared";

const runtime: RuntimeInfo = {
  id: "managed",
  label: "테스트 실행기",
  protected: true,
  available: true,
  installed: true,
  auth: "configured",
  location: "external",
  model: "test",
  install_url: null,
  detail: "",
};
const scope = { engine: "managed", evidence_refs: ["e1"], additional_terms: ["합성 프로젝트"] };
const preview = {
  preview_id: "test-once",
  expires_in_seconds: 90,
  payload: { messages: [{ role: "user", content: "[PII:TERM_01]의 변경 공지" }] },
};

function renderPreview() {
  const execute = vi.fn();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ExternalPreview
        path="/unit/run"
        runtime={runtime}
        scope={scope}
        disabled={false}
        execute={execute}
      />
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "전송 내용 미리보기" }));
  return execute;
}
afterEach(() => vi.restoreAllMocks());

it("previews locally, requires separate consent and consumes the server identifier only once", async () => {
  const post = vi.spyOn(apiClient, "post").mockResolvedValue(preview);
  const execute = renderPreview();
  const send = await screen.findByRole("button", { name: "승인한 내용으로 실행" });
  expect(post).toHaveBeenCalledTimes(1);
  expect(post).toHaveBeenCalledWith("/unit/run/preview", {
    ...scope,
    allow_external: false,
  });
  expect(screen.getByText("[PII:TERM_01]의 변경 공지", { exact: true })).toBeVisible();
  expect(send).toBeDisabled();
  expect(execute).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(send);
  expect(execute).toHaveBeenCalledTimes(1);
  expect(execute).toHaveBeenCalledWith("test-once");
  await waitFor(() => expect(screen.queryByRole("checkbox")).toBeNull());
});

it("discards consent and disables dispatch on timeout", async () => {
  vi.spyOn(apiClient, "post").mockResolvedValue({ ...preview, expires_in_seconds: 0.05 });
  const execute = renderPreview();
  await screen.findByText(/미리보기가 만료됐습니다/);
  expect(screen.queryByRole("button", { name: "승인한 내용으로 실행" })).toBeNull();
  expect(execute).not.toHaveBeenCalled();
});
