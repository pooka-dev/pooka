import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api-client";
import { WorkspaceCopyProvider } from "@/lib/workspace-copy";
import { ExternalPreview } from "./external-preview";
import { adaptOutboundPreview, type OutboundReviewDecision } from "./outbound-review";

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

function renderPreview({
  decision,
  data = preview,
  locale = "ko",
}: {
  decision?: OutboundReviewDecision;
  data?: typeof preview;
  locale?: "ko" | "en";
} = {}) {
  const execute = vi.fn().mockResolvedValue(undefined);
  const prepare = vi.fn().mockResolvedValue(adaptOutboundPreview(data, decision));
  const recover = vi.fn();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <WorkspaceCopyProvider value={locale}>
        <ExternalPreview
          runtimeLabel="Synthetic engine"
          excerpts={[{ evidence_ref: "e1", location: "Sample HWPX §1" }]}
          disabled={false}
          rechecking={false}
          canChooseLocal
          prepare={prepare}
          execute={execute}
          recover={recover}
        />
      </WorkspaceCopyProvider>
    </QueryClientProvider>,
  );
  const trigger = screen.getByRole("button", {
    name: locale === "ko" ? "전송 내용 미리보기" : "Preview outgoing content",
  });
  return { execute, prepare, recover, trigger };
}
afterEach(() => vi.restoreAllMocks());

it("previews locally, requires separate consent and consumes the server identifier only once", async () => {
  const { execute, prepare, trigger } = renderPreview({ decision: { kind: "safe" } });
  fireEvent.click(trigger);
  const send = await screen.findByRole("button", { name: "승인한 내용으로 실행" });
  expect(prepare).toHaveBeenCalledTimes(1);
  expect(screen.getByText("[W1#a7]의 변경 공지", { exact: true })).toBeVisible();
  expect(screen.getByTestId("outbound-body").textContent).toBe(body);
  expect(screen.getByText(`전체 전송 본문 · ${preview.body_bytes}바이트`)).toBeInTheDocument();
  expect(screen.getByText(preview.destination, { exact: false })).toBeVisible();
  expect(screen.getByText("Sample HWPX §1")).toBeVisible();
  expect(send).toBeDisabled();
  expect(execute).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(send);
  expect(execute).toHaveBeenCalledTimes(1);
  expect(execute).toHaveBeenCalledWith({ kind: "consent", previewId: "test-once" });
  await waitFor(() => expect(screen.queryByRole("checkbox")).toBeNull());
});

it("discards consent and disables dispatch on timeout", async () => {
  const { execute, trigger } = renderPreview({ data: { ...preview, expires_in_seconds: 0.2 } });
  fireEvent.click(trigger);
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

it("gates the English consent behind a distinct review and resets both on a fresh preview", async () => {
  const { execute, prepare, trigger } = renderPreview({
    decision: { kind: "review-required" },
    locale: "en",
  });
  const keyboard = userEvent.setup();
  await keyboard.tab();
  expect(trigger).toHaveFocus();
  await keyboard.keyboard("{Enter}");
  const heading = await screen.findByRole("heading", { name: "Review the excerpts" });
  expect(heading).toHaveFocus();
  expect(screen.getByRole("status")).toHaveTextContent(/Names, organizations, and addresses/);
  await keyboard.tab();
  expect(screen.getByRole("region", { name: /pseudonymized/i })).toHaveFocus();
  const reviewed = screen.getByRole("checkbox", { name: /I checked the remaining text/ });
  const consent = screen.getByRole("checkbox", { name: /I agree to send/ });
  expect(consent).toBeDisabled();
  fireEvent.click(reviewed);
  fireEvent.click(consent);
  fireEvent.click(reviewed);
  expect(consent).not.toBeChecked();
  expect(consent).toBeDisabled();
  expect(execute).not.toHaveBeenCalled();
  fireEvent.click(reviewed);
  fireEvent.click(consent);
  fireEvent.click(screen.getByRole("button", { name: "Cancel preview" }));
  expect(trigger).toHaveFocus();
  expect(screen.queryByRole("checkbox")).toBeNull();
  prepare.mockResolvedValue(
    adaptOutboundPreview({ ...preview, preview_id: "new" }, { kind: "review-required" }),
  );
  fireEvent.click(trigger);
  const newReview = await screen.findByRole("checkbox", { name: /I checked the remaining text/ });
  expect(newReview).not.toBeChecked();
  fireEvent.click(newReview);
  fireEvent.click(screen.getByRole("checkbox", { name: /I agree to send/ }));
  fireEvent.click(screen.getByRole("button", { name: "Execute with the approved content" }));
  await waitFor(() =>
    expect(execute).toHaveBeenCalledWith({
      kind: "review-and-consent",
      previewId: "new",
      bodySha256: preview.body_sha256,
      destination: preview.destination,
    }),
  );
});

it.each([
  ["known-value", /가리기로 지정한 값이 남아 있습니다/],
  ["restricted-text", /남은 자유문은 외부로 보낼 수 없습니다/],
] as const)("shows recovery without approval for %s", async (reason, text) => {
  const { execute, recover, trigger } = renderPreview({ decision: { kind: "blocked", reason } });
  fireEvent.click(trigger);
  expect(await screen.findByRole("alert")).toHaveTextContent(text);
  expect(screen.getByRole("heading", { name: "외부 전송이 차단되었습니다" })).toHaveFocus();
  expect(screen.queryByRole("checkbox")).toBeNull();
  expect(screen.queryByTestId("outbound-body")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "발췌 다시 선택" }));
  expect(recover).toHaveBeenCalledWith("evidence");
  expect(execute).not.toHaveBeenCalled();
});

it("turns a known value found at execution into the known-value block with recovery", async () => {
  const { execute, trigger } = renderPreview({ decision: { kind: "safe" } });
  execute.mockRejectedValue(new ApiError(422, "synthetic", { code: "KNOWN_VALUE_REMAINS" }));
  fireEvent.click(trigger);
  fireEvent.click(await screen.findByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "승인한 내용으로 실행" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(/가리기로 지정한 값이 남아 있습니다/);
  expect(screen.queryByRole("checkbox")).toBeNull();
  expect(screen.getByRole("button", { name: "마스킹 표현 추가" })).toBeVisible();
  expect(execute).toHaveBeenCalledTimes(1);
});

it("requires another approval when the server rejects an expired preview", async () => {
  const { execute, trigger } = renderPreview();
  execute.mockRejectedValue(new ApiError(422, "synthetic expiry", { code: "PREVIEW_EXPIRED" }));
  fireEvent.click(trigger);
  fireEvent.click(await screen.findByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "승인한 내용으로 실행" }));
  expect(await screen.findByText(/미리보기가 만료됐습니다/)).toHaveAttribute("role", "status");
  expect(trigger).toHaveFocus();
  expect(screen.getByTestId("outbound-body").textContent).toBe(body);
  expect(screen.queryByRole("checkbox")).toBeNull();
  fireEvent.click(trigger);
  expect(await screen.findByRole("checkbox")).not.toBeChecked();
  expect(execute).toHaveBeenCalledTimes(1);
});
