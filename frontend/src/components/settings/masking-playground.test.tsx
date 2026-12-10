import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { MaskingPreview } from "@/api/masking-preview";
import { apiClient } from "@/lib/api-client";
import { MaskingPlayground } from "./masking-playground";

afterEach(() => vi.restoreAllMocks());

const masked: MaskingPreview = {
  masked: "연락처는 [T1#ab12cd]입니다.",
  replacements: [{ token: "[T1#ab12cd]", kind: "TEL", original: "010-2345-6789", start: 5, end: 18 }],
  ner_enabled: false,
  limit: 4000,
};

function show() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MaskingPlayground />
    </QueryClientProvider>,
  );
}

it("masks a preset sample on the device and lists each stand-in with its original", async () => {
  const post = vi.spyOn(apiClient, "post").mockResolvedValue(masked);
  show();
  const input = screen.getByRole("textbox", { name: "확인할 문장" });

  fireEvent.click(screen.getByRole("button", { name: "전화번호" }));
  expect(input).toHaveValue("연락처는 010-2345-6789입니다.");
  fireEvent.click(screen.getByRole("button", { name: "가명처리 확인" }));

  await waitFor(() => expect(post).toHaveBeenCalledWith(
    "/workbench/runtime/masking-preview", { text: "연락처는 010-2345-6789입니다." },
  ));
  expect(await screen.findByTestId("masking-output")).toHaveTextContent("연락처는 [T1#ab12cd]입니다.");
  const row = within(screen.getByRole("table")).getByRole("row", { name: /T1#ab12cd/ });
  expect(row).toHaveTextContent("전화번호");
  expect(row).toHaveTextContent("010-2345-6789");
  expect(screen.getByText(/한국어 NER이 꺼져 있어/)).toBeInTheDocument();
});

it("appends samples on new lines, counts characters and caps the input", () => {
  show();
  const input = screen.getByRole("textbox", { name: "확인할 문장" });
  expect(input).toHaveAttribute("maxLength", "4000");
  expect(screen.getByRole("button", { name: "가명처리 확인" })).toBeDisabled();

  fireEvent.click(screen.getByRole("button", { name: "이메일" }));
  fireEvent.click(screen.getByRole("button", { name: "이름·직함" }));

  expect(input).toHaveValue("회신은 kim.minji@example.co.kr로 보내 주세요.\n김민지 과장에게 전달해 주세요.");
  expect(screen.getByText(/\/ 4,000자/)).toHaveTextContent(`${(input as HTMLTextAreaElement).value.length} / 4,000자`);
});

it("marks the result stale after editing and clears everything", async () => {
  vi.spyOn(apiClient, "post").mockResolvedValue(masked);
  show();
  const input = screen.getByRole("textbox", { name: "확인할 문장" });
  fireEvent.change(input, { target: { value: "연락처는 010-2345-6789입니다." } });
  fireEvent.keyDown(input, { key: "Enter", ctrlKey: true });
  await screen.findByTestId("masking-output");

  fireEvent.change(input, { target: { value: "다른 문장" } });
  expect(screen.getByText(/입력이 바뀌었습니다/)).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "지우기" }));
  expect(input).toHaveValue("");
  expect(screen.queryByTestId("masking-output")).not.toBeInTheDocument();
});

it("shows the reason when masking fails", async () => {
  vi.spyOn(apiClient, "post").mockRejectedValue(new Error("다른 개인정보 검사가 진행 중입니다."));
  show();
  fireEvent.change(screen.getByRole("textbox", { name: "확인할 문장" }), { target: { value: "010-2345-6789" } });
  fireEvent.click(screen.getByRole("button", { name: "가명처리 확인" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("다른 개인정보 검사가 진행 중입니다.");
});
