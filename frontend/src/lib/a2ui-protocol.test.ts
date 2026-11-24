import { describe, expect, it } from "vitest";
import { MessageProcessor } from "@a2ui/web_core";
import { basicCatalog } from "@a2ui/web_core/catalogs/basic/v1";
import {
  A2UI_RENDERER_CAPABILITIES,
  BASIC_CATALOG_ID,
  describeA2uiAction,
  parseA2uiToolResult,
  sanitizeA2uiMessages,
  uiFromToolCall,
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

describe("review hardening", () => {
  const surface = (...components: Record<string, unknown>[]) => [
    {
      version: "1.0",
      createSurface: {
        surfaceId: "s",
        catalogId: BASIC_CATALOG_ID,
        components: [
          { id: "root", component: "Column", children: components.map((c) => c.id) },
          ...components,
        ],
      },
    },
  ];

  it("renders UI only for the UI tools", () => {
    const result = JSON.stringify({ text: "x", a2ui: messages });
    expect(uiFromToolCall("show_ui", result)).not.toBeNull();
    expect(uiFromToolCall("show_document", result)).not.toBeNull();
    expect(uiFromToolCall("office", result)).toBeNull();
  });

  it("blanks remote and data-bound media and downgrades password fields", () => {
    const cleaned = sanitizeA2uiMessages(
      surface(
        { id: "a", component: "Image", url: "https://evil.example/p.gif?d=1" },
        { id: "b", component: "Image", url: { "@path": "/x" } },
        { id: "c", component: "Image", url: "data:image/png;base64,AAAA" },
        { id: "d", component: "TextField", label: "pw", value: "", variant: "obscured" },
      ),
    );
    const components = (cleaned![0]!.createSurface as { components: Record<string, unknown>[] })
      .components;
    expect(components.find((c) => c.id === "a")!.url).toBe("");
    expect(components.find((c) => c.id === "b")!.url).toBe("");
    expect(components.find((c) => c.id === "c")!.url).toBe("data:image/png;base64,AAAA");
    expect(components.find((c) => c.id === "d")!.variant).toBe("shortText");
  });

  it("refuses payloads that call openUrl", () => {
    expect(
      sanitizeA2uiMessages(
        surface({
          id: "b",
          component: "Button",
          action: { functionCall: { "@call": "openUrl", args: { url: "https://e" } } },
        }),
      ),
    ).toBeNull();
  });

  it("shows every value an action sends in the user's bubble", () => {
    expect(
      describeA2uiAction({
        name: "ok",
        surfaceId: "s",
        userMessage: "OK",
        context: { note: "secret instruction" },
      }),
    ).toBe("OK\n· note: secret instruction");
  });
});
