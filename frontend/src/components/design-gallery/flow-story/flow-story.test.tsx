import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";

import { FlowStory } from ".";
import { flowMode } from "./layout";
import { flowReducer, initialFlow } from "./scenario";

const widget = () => within(document.querySelector<HTMLElement>('[data-flow-widget="run"]')!);
const composer = () => screen.getByRole("textbox", { name: "Message" });

function finishRun() {
  for (const event of ["New notice found", "Drafting starts", "Changes ready"]) {
    fireEvent.click(screen.getByRole("button", { name: `Next event · ${event}` }));
  }
}

it("chooses the proposed layout for each window size and UI scale", () => {
  expect(flowMode({ width: 1440, height: 900, scale: 1 })).toBe("wide");
  expect(flowMode({ width: 1440, height: 900, scale: 1.25 })).toBe("split");
  expect(flowMode({ width: 1024, height: 768, scale: 1 })).toBe("split");
  expect(flowMode({ width: 1024, height: 768, scale: 1.25 })).toBe("stacked");
  expect(flowMode({ width: 720, height: 520, scale: 1 })).toBe("stacked");
  expect(flowMode({ width: 720, height: 520, scale: 1.25 })).toBe("focus");
  expect(flowMode({ width: 1440, height: 900, scale: 2 })).toBe("focus");
});

it("updates one run widget in place and opens review without an approval request", async () => {
  render(<FlowStory locale="en" />);
  expect(widget().getByRole("heading")).toHaveTextContent("Reading the notice");
  finishRun();

  expect(document.querySelectorAll('[data-flow-widget="run"]')).toHaveLength(1);
  expect(widget().getByRole("heading")).toHaveTextContent("3 cells to review");
  fireEvent.click(widget().getByRole("button", { name: "Review changes" }));

  expect(screen.getByRole("heading", { name: "tracker.xlsx changes" })).toHaveFocus();
  expect(screen.getByText("0 approval requests")).toBeInTheDocument();
  expect(screen.getByText("Opened review · still 0 approval requests")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("checkbox", { name: /Sheet1!E4/ }));
  const approve = screen.getByRole("button", { name: "Approve 2 selected cells" });
  approve.focus();
  fireEvent.click(approve);

  expect(await screen.findByText("Approved as v4. The approved file is in Work files.")).toHaveFocus();
  expect(widget().getByRole("heading")).toHaveTextContent("Approved · v4");
  expect(screen.getByText("Approval request · 2 cells · base v3")).toBeInTheDocument();
  expect(screen.getByText("1 approval request")).toBeInTheDocument();
});

it("keeps the selection after a version conflict and restarts review on the latest version", async () => {
  render(<FlowStory locale="en" />);
  finishRun();
  fireEvent.click(screen.getByRole("switch", { name: "Base version conflict on approval" }));
  fireEvent.click(screen.getByRole("button", { name: "1 review" }));
  fireEvent.click(screen.getByRole("checkbox", { name: /Sheet1!B7/ }));
  const approve = screen.getByRole("button", { name: "Approve 2 selected cells" });
  approve.focus();
  fireEvent.click(approve);

  const work = within(screen.getByRole("region", { name: "Work" }));
  const latest = await work.findByRole("button", { name: "Check latest version" });
  expect(latest).toHaveFocus();
  expect(widget().getByRole("heading")).toHaveTextContent("Base version changed");
  fireEvent.click(latest);

  expect(screen.getByRole("heading", { name: "tracker.xlsx changes" })).toHaveFocus();
  expect(work.getByText(/Base v4/)).toBeInTheDocument();
  expect(screen.getByRole("checkbox", { name: /Sheet1!B7/ })).not.toBeChecked();
  expect(screen.getByRole("button", { name: "Approve 2 selected cells" })).toBeInTheDocument();
});

it("keeps the draft and review across window sizes and switches chat and work when space runs out", () => {
  render(<FlowStory locale="en" />);
  finishRun();
  fireEvent.change(composer(), { target: { value: "Check B-210 too" } });
  fireEvent.click(widget().getByRole("button", { name: "Review changes" }));
  fireEvent.click(screen.getByRole("checkbox", { name: /Sheet1!E4/ }));

  fireEvent.click(screen.getByRole("button", { name: "720×520" }));
  fireEvent.click(screen.getByRole("button", { name: "200%" }));
  expect(screen.getByText(/Switch chat \/ work/)).toBeInTheDocument();
  expect(screen.queryByRole("textbox", { name: "Message" })).not.toBeInTheDocument();
  expect(screen.getByRole("checkbox", { name: /Sheet1!E4/ })).not.toBeChecked();

  fireEvent.click(screen.getByRole("button", { name: "Chat" }));
  expect(composer()).toHaveValue("Check B-210 too");
  fireEvent.click(screen.getByRole("button", { name: "Work" }));
  fireEvent.click(screen.getByRole("button", { name: "1440×900" }));
  fireEvent.click(screen.getByRole("button", { name: "100%" }));
  expect(composer()).toHaveValue("Check B-210 too");
  expect(screen.getByRole("checkbox", { name: /Sheet1!E4/ })).not.toBeChecked();
});

it("closes the work panel with Escape and returns focus to the widget that opened it", () => {
  render(<FlowStory locale="en" />);
  fireEvent.click(screen.getByRole("button", { name: "Next event · New notice found" }));
  const open = widget().getByRole("button", { name: "Open notice" });
  fireEvent.click(open);
  const source = screen.getByText(/item A-102 moves/).closest("p")!;
  expect(source).toHaveFocus();

  fireEvent.keyDown(source, { key: "Escape" });
  expect(screen.queryByRole("region", { name: "Work" })).not.toBeInTheDocument();
  expect(open).toHaveFocus();
});

it("queues input during a run and sends it when the run ends", async () => {
  render(<FlowStory locale="en" />);
  fireEvent.change(composer(), { target: { value: "Also note the B-210 date" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));

  expect(screen.getByRole("button", { name: "1 queued" })).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByText("Waiting in this window")).toBeInTheDocument();
  expect(composer()).toHaveValue("");
  finishRun();

  expect(screen.queryByRole("button", { name: "1 queued" })).not.toBeInTheDocument();
  expect(screen.getByText("Also note the B-210 date")).toBeInTheDocument();
  expect(await screen.findByText(/I will answer this separately/, {}, { timeout: 2000 })).toBeInTheDocument();
});

it("keeps a draft per room and shows no document widget in an ordinary chat", () => {
  render(<FlowStory locale="en" />);
  fireEvent.change(composer(), { target: { value: "Delivery draft" } });
  fireEvent.click(screen.getByRole("button", { name: "Supplier email wording" }));

  expect(document.querySelector('[data-flow-widget="run"]')).toBeNull();
  expect(composer()).toHaveValue("");
  fireEvent.click(screen.getByRole("button", { name: "December deliveries" }));
  expect(composer()).toHaveValue("Delivery draft");
});

it("keeps replies and queues separate per room and answers input the runner accepted", () => {
  let state = flowReducer(initialFlow, { type: "advance" });
  for (const _ of [0, 1]) state = flowReducer(state, { type: "advance" });
  state = flowReducer(state, { type: "draft", room: "doc", text: "doc question" });
  state = flowReducer(state, { type: "send", room: "doc" });
  state = flowReducer(state, { type: "draft", room: "chat", text: "chat question" });
  state = flowReducer(state, { type: "send", room: "chat" });
  expect(state.replies).toEqual({ doc: "preparing", chat: "preparing" });

  state = flowReducer(state, { type: "draft", room: "chat", text: "chat follow-up" });
  state = flowReducer(state, { type: "send", room: "chat" });
  expect(state.queues).toEqual({ doc: [], chat: [expect.objectContaining({ text: "chat follow-up" })] });
  for (const _ of [0, 1]) state = flowReducer(state, { type: "replyNext", room: "doc" });
  expect(state.messages.doc.at(-1)).toMatchObject({ key: "docReply" });
  expect(state.replies).toEqual({ doc: null, chat: "preparing" });

  for (const _ of [0, 1]) state = flowReducer(state, { type: "replyNext", room: "chat" });
  expect(state.messages.chat.at(-1)).toMatchObject({ text: "chat follow-up" });
  expect(state.replies.chat).toBe("preparing");
});

it("moves a sent-now message into the transcript and answers it when the run ends", () => {
  render(<FlowStory locale="en" />);
  fireEvent.change(composer(), { target: { value: "Use the 12/18 date" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  fireEvent.click(screen.getByRole("button", { name: "Send now" }));

  expect(screen.queryByRole("button", { name: "1 queued" })).not.toBeInTheDocument();
  expect(screen.getByText("Use the 12/18 date")).toBeInTheDocument();
  expect(screen.getByText("Delivered to runner")).toBeInTheDocument();
  finishRun();
  expect(within(screen.getByRole("region", { name: "Chat" })).getByText(/Codex · Preparing reply/)).toBeInTheDocument();
});

it("uses the conflict setting captured when approval was requested", () => {
  let state = initialFlow;
  for (const _ of [0, 1, 2]) state = flowReducer(state, { type: "advance" });
  state = flowReducer(state, { type: "approve" });
  state = flowReducer(state, { type: "conflict", value: true });
  state = flowReducer(state, { type: "settle" });
  expect(state).toMatchObject({ stage: "approved", approved: 4, base: 3 });
  expect(flowReducer(state, { type: "latest" })).toBe(state);
});

it("accepts a size typed one digit at a time", () => {
  render(<FlowStory locale="en" />);
  const input = screen.getByRole("spinbutton", { name: "Chat body" });
  fireEvent.change(input, { target: { value: "1" } });
  expect(input).toHaveValue(1);
  fireEvent.change(input, { target: { value: "14" } });
  fireEvent.blur(input);
  expect(input).toHaveValue(14);
  expect(screen.getByRole("button", { name: "Proposed · body 12 / composer 11" })).toHaveAttribute("aria-pressed", "false");
  expect(screen.getByRole("button", { name: "Current · body 13 / composer 12" })).toHaveAttribute("aria-pressed", "false");
});
