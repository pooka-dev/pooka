import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import { ChatStory, ConsentStory } from ".";
import { storyMessages } from "./messages";

it("stops a local sample response and retains the partial text", async () => {
  render(<ChatStory locale="en" />);

  fireEvent.click(screen.getByRole("button", { name: "Insert sample question" }));
  const composer = screen.getByRole("textbox", { name: "Message" });
  expect(composer).toHaveFocus();
  expect(composer).toHaveValue(storyMessages.en.chat.question);
  fireEvent.click(screen.getByRole("button", { name: "Send message" }));

  const partial = await screen.findByText(/Row 2 of the November notice/);
  fireEvent.click(screen.getByRole("button", { name: "Stop run" }));

  expect(await screen.findByText(/The partial reply is still available/)).toBeInTheDocument();
  expect(partial).toBeInTheDocument();
  expect(composer).toHaveFocus();
});

it("invalidates a consented preview when scope changes and on expiry", () => {
  render(<ConsentStory locale="en" />);

  fireEvent.click(screen.getByRole("button", { name: "Preview transfer" }));
  const approve = screen.getByRole("button", { name: "Send reviewed content" });
  expect(approve).toBeDisabled();
  fireEvent.click(screen.getByRole("checkbox", { name: /I authorize/ }));
  expect(approve).toBeEnabled();
  fireEvent.click(screen.getByRole("checkbox", { name: /Include the workbook/ }));
  expect(approve).not.toBeInTheDocument();

  const review = screen.getByRole("button", { name: "Review transfer again" });
  fireEvent.click(review);
  expect(screen.getByText(storyMessages.en.consent.change)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Send reviewed content" })).toBeDisabled();
  const expire = screen.getByRole("button", { name: "Simulate expiry" });
  expire.focus();
  fireEvent.click(expire);

  expect(screen.getByRole("status")).toHaveTextContent(/The preview expired/);
  expect(review).toHaveFocus();
});
