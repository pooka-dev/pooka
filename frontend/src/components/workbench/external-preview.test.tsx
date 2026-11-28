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
// The server's exact bytes: compact keys, one space after the colon, a trailing newline. A
// re-serialization of `payload` would not reproduce them.
const body = '{"messages":[{"role": "user","content":"[W1#a7]의 변경 공지"}]}\n';
const preview = {
  preview_id: "test-once",
  expires_in_seconds: 90,
  payload: { messages: [{ role: "user", content: "[W1#a7]의 변경 공지" }] },
  destination: "https://inference.example.test/v1/chat/completions",
  body,
  body_sha256: "0".repeat(64),
  body_bytes: new TextEncoder().encode(body).length,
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
  expect(screen.getByText("[W1#a7]의 변경 공지", { exact: true })).toBeVisible();
  expect(screen.getByTestId("outbound-body").textContent).toBe(body);
  expect(screen.getByText(`전체 전송 본문 · ${preview.body_bytes}바이트`)).toBeInTheDocument();
  expect(screen.getByText(preview.destination, { exact: false })).toBeVisible();
  expect(send).toBeDisabled();
  expect(execute).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(send);
  expect(execute).toHaveBeenCalledTimes(1);
  expect(execute).toHaveBeenCalledWith("test-once");
  await waitFor(() => expect(screen.queryByRole("checkbox")).toBeNull());
});

it("discards consent and disables dispatch on timeout", async () => {
  vi.spyOn(apiClient, "post").mockResolvedValue({ ...preview, expires_in_seconds: 0.2 });
  const execute = renderPreview();
  const send = await screen.findByRole("button", { name: "승인한 내용으로 실행" });
  fireEvent.click(screen.getByRole("checkbox"));
  send.focus();
  expect(send).toHaveFocus();
  await screen.findByText(/미리보기가 만료됐습니다/);
  expect(screen.getByRole("button", { name: "전송 내용 다시 확인" })).toHaveFocus();
  expect(screen.getByRole("region", { name: "가명 처리된 내용" })).toHaveTextContent("[W1#a7]");
  expect(screen.queryByRole("button", { name: "승인한 내용으로 실행" })).toBeNull();
  expect(execute).not.toHaveBeenCalled();
});
