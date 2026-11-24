import { describe, expect, it } from "vitest";
import { MessageProcessor } from "@a2ui/web_core";
import { basicCatalog } from "@a2ui/web_core/catalogs/basic/v1";
import {
  A2UI_RENDERER_CAPABILITIES,
  BASIC_CATALOG_ID,
  describeA2uiAction,
  parseA2uiToolResult,
  workspacePreviewUrl,
} from "./a2ui-protocol";
import { officeCatalog } from "@/components/a2ui/office-catalog";

const messages = [
  { version: "1.0", createSurface: { surfaceId: "s", catalogId: BASIC_CATALOG_ID } },
];

describe("parseA2uiToolResult", () => {
  it("parses the backend's JSON envelope", () => {
    const parsed = parseA2uiToolResult(JSON.stringify({ text: "Shown", a2ui: messages }));
    expect(parsed).toEqual({ text: "Shown", messages });
  });

  it("accepts an already-parsed object", () => {
    expect(parseA2uiToolResult({ a2ui: messages })?.messages).toHaveLength(1);
  });

  it.each([
    undefined,
    "",
    "plain text",
    "{not json",
    '{"a2ui": []}',
    '{"text": "x"}',
    '{"a2ui": [1, {"x": 1}]}',
  ])("returns null for %j", (value) => {
    expect(parseA2uiToolResult(value)).toBeNull();
  });
});

describe("describeA2uiAction", () => {
  it("prefers the userMessage", () => {
    expect(describeA2uiAction({ name: "x", surfaceId: "s", userMessage: " Make slides " })).toBe(
      "Make slides",
    );
  });
  it("humanizes the action name", () => {
    expect(describeA2uiAction({ name: "make_slides", surfaceId: "s" })).toBe("Make slides");
  });
});

it("capabilities match what the renderer itself would advertise", () => {
  const processor = new MessageProcessor([basicCatalog as never, officeCatalog as never]);
  expect(processor.getRendererCapabilities({ versions: ["1.0"] })).toEqual(
    A2UI_RENDERER_CAPABILITIES,
  );
});

it("builds encoded workspace URLs", () => {
  expect(workspacePreviewUrl("c 1", "Q4 report.docx")).toBe(
    "/api/conversations/c%201/workspace/Q4%20report.docx/preview",
  );
});
