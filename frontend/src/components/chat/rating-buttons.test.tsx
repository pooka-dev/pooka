import { fireEvent, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { expect, it } from "vitest";
import messages from "../../../messages/en.json";
import { RatingButtons } from "./rating-buttons";

it("keeps a typed comment when another answer's comment panel replaces it", () => {
  render(
    <NextIntlClientProvider locale="en" messages={{ chat: messages.chat, common: messages.common }}>
      {["a", "b"].map((id) => (
        <RatingButtons key={id} messageId={id} conversationId="room" currentRating={null} isAssistant />
      ))}
    </NextIntlClientProvider>,
  );
  const [first, second] = screen.getAllByTitle(messages.chat.notHelpful);
  fireEvent.click(first!);
  fireEvent.change(screen.getByPlaceholderText(messages.chat.describeIssue), { target: { value: "A의 초안" } });
  fireEvent.click(second!);
  expect(screen.getAllByRole("complementary")).toHaveLength(1);
  expect(screen.getByPlaceholderText(messages.chat.describeIssue)).toHaveValue("");
  fireEvent.click(screen.getAllByRole("button", { name: messages.common.cancel }).at(-1)!);
  fireEvent.click(first!);
  expect(screen.getByPlaceholderText(messages.chat.describeIssue)).toHaveValue("A의 초안");
});
