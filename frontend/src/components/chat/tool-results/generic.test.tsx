import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import { WorkspaceCopyProvider } from "@/lib/workspace-copy";
import type { ToolCall } from "@/types/chat";
import { GenericToolResult, RawToolView } from "./generic";

it("shares argument formatting while preserving the exact raw output", () => {
  const toolCall: ToolCall = {
    id: "tool-1",
    name: "document_tool",
    args: { cell: "B4" },
    result: { total: 2 },
    status: "completed",
  };
  const resultText = '{"total":2}';
  const raw = render(<RawToolView toolCall={toolCall} resultText={resultText} />);
  const formatted = render(<GenericToolResult toolCall={toolCall} resultText={resultText} />);
  expect([...raw.container.querySelectorAll("pre")].map((node) => node.textContent)).toEqual([
    '{\n  "cell": "B4"\n}',
    resultText,
  ]);
  expect([...formatted.container.querySelectorAll("pre")].map((node) => node.textContent)).toEqual([
    '{\n  "cell": "B4"\n}',
    '{\n  "total": 2\n}',
  ]);
});

it("shows the empty-arguments notice only in raw view", () => {
  const toolCall: ToolCall = { id: "tool-2", name: "document_tool", args: {}, status: "completed" };
  const { getByText, queryByText, rerender } = render(
    <WorkspaceCopyProvider value="en">
      <RawToolView toolCall={toolCall} resultText="" />
    </WorkspaceCopyProvider>,
  );
  expect(getByText("No arguments")).toBeVisible();
  rerender(
    <WorkspaceCopyProvider value="en">
      <GenericToolResult toolCall={toolCall} resultText="" />
    </WorkspaceCopyProvider>,
  );
  expect(queryByText("No arguments")).toBeNull();
});
