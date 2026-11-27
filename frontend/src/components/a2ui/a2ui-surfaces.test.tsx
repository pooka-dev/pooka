import { describe, expect, it, vi } from "vitest";
import { fireEvent, render as renderReact, screen, waitFor } from "@testing-library/react";
import type { ReactElement } from "react";
import { WorkspaceCopyProvider } from "@/lib/workspace-copy";
import A2uiSurfaces from "./a2ui-surfaces";
import { A2uiHostProvider } from "./a2ui-context";
import { BASIC_CATALOG_ID, OFFICE_CATALOG_ID } from "@/lib/a2ui-protocol";

const inEnglish = (child: ReactElement) => <WorkspaceCopyProvider value="en">{child}</WorkspaceCopyProvider>;
const render = (child: ReactElement) => renderReact(inEnglish(child));

// Same shape the backend's document_surface()/compile_ui() produce.
const messages = [
  {
    version: "1.0",
    createSurface: {
      surfaceId: "doc_test",
      catalogId: BASIC_CATALOG_ID,
      components: [
        {
          id: "root",
          component: "Column",
          "@catalogId": BASIC_CATALOG_ID,
          children: ["summary", "document", "btn"],
        },
        {
          id: "summary",
          component: "Text",
          "@catalogId": BASIC_CATALOG_ID,
          text: "Five slides about Q4.",
        },
        {
          id: "document",
          component: "OfficeDocument",
          "@catalogId": OFFICE_CATALOG_ID,
          file: "deck.pptx",
          title: "Q4 deck",
        },
        {
          id: "btn",
          component: "Button",
          "@catalogId": BASIC_CATALOG_ID,
          child: "btn_label",
          action: { event: { name: "make_shorter", context: { file: "deck.pptx" } } },
        },
        {
          id: "btn_label",
          component: "Text",
          "@catalogId": BASIC_CATALOG_ID,
          text: "Make it shorter",
        },
      ],
    },
  },
];

function renderSurfaces(onAction = vi.fn(), busy = false) {
  render(
    <A2uiHostProvider value={{ conversationId: "conv-1", onAction, busy }}>
      <A2uiSurfaces messages={messages} />
    </A2uiHostProvider>,
  );
  return onAction;
}

describe("A2uiSurfaces", () => {
  it("renders basic and office components", async () => {
    renderSurfaces();
    const card = await screen.findByTestId("office-document");
    expect(card).toHaveTextContent("Q4 deck");
    const download = screen.getByText("Download").closest("a");
    expect(download).toHaveAttribute("href", "/api/conversations/conv-1/workspace/deck.pptx");
    const frame = card.querySelector("iframe");
    expect(frame).toHaveAttribute("src", "/api/conversations/conv-1/workspace/deck.pptx/preview");
    expect(frame).toHaveAttribute("sandbox", "allow-scripts");
  });

  it("sends button actions with their context to the host", async () => {
    const onAction = renderSurfaces();
    const host = await screen.findByTestId("a2ui-surfaces");
    // Text renders through the (lazy) markdown component, so wait for the label.
    const button = await waitFor(() => {
      const found = Array.from(host.querySelectorAll("button")).find((b) =>
        b.textContent?.includes("Make it shorter"),
      );
      expect(found).toBeDefined();
      return found!;
    });
    fireEvent.click(button);
    await waitFor(() => expect(onAction).toHaveBeenCalledTimes(1));
    expect(onAction.mock.calls[0]?.[0]).toMatchObject({
      name: "make_shorter",
      surfaceId: "doc_test",
      context: { file: "deck.pptx" },
    });
  });

  it("drops actions while the agent is busy", async () => {
    const onAction = renderSurfaces(vi.fn(), true);
    const host = await screen.findByTestId("a2ui-surfaces");
    await waitFor(() => expect(host.querySelector("button")).not.toBeNull());
    fireEvent.click(host.querySelector("button")!);
    await new Promise((r) => setTimeout(r, 50));
    expect(onAction).not.toHaveBeenCalled();
  });

  it("survives re-renders that pass an equal but new messages array", async () => {
    const tree = () => (
      <A2uiHostProvider value={{ conversationId: "conv-1" }}>
        <A2uiSurfaces messages={structuredClone(messages)} />
      </A2uiHostProvider>
    );
    const view = render(tree());
    await screen.findByTestId("office-document");
    view.rerender(inEnglish(tree()));
    view.rerender(inEnglish(tree()));
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByText(/could not be displayed/)).toBeNull();
    expect(screen.getAllByTestId("office-document")).toHaveLength(1);
  });

  it("shows an error for messages the renderer rejects", async () => {
    render(
      <A2uiSurfaces
        messages={[{ version: "1.0", updateComponents: { surfaceId: "missing", components: [] } }]}
      />,
    );
    expect(await screen.findByText(/could not be displayed/)).toBeInTheDocument();
  });
});

describe("Diagram component", () => {
  // Same shape the backend's diagram_surface() produces.
  const diagramMessages = [
    {
      version: "1.0",
      createSurface: {
        surfaceId: "diagram_test",
        catalogId: BASIC_CATALOG_ID,
        components: [
          {
            id: "root",
            component: "Column",
            "@catalogId": BASIC_CATALOG_ID,
            children: ["diagram"],
          },
          {
            id: "diagram",
            component: "Diagram",
            "@catalogId": OFFICE_CATALOG_ID,
            file: "checkout-flow.html",
            image: "checkout-flow.svg",
            title: "Checkout flow",
          },
        ],
      },
    },
  ];

  it("frames the viewer in a sandbox and offers SVG + HTML downloads", async () => {
    render(
      <A2uiHostProvider value={{ conversationId: "conv-1", onAction: vi.fn(), busy: false }}>
        <A2uiSurfaces messages={diagramMessages} />
      </A2uiHostProvider>,
    );
    const card = await screen.findByTestId("diagram");
    expect(card).toHaveTextContent("Checkout flow");
    const frame = card.querySelector("iframe");
    expect(frame).toHaveAttribute(
      "src",
      "/api/conversations/conv-1/workspace/checkout-flow.html/preview",
    );
    expect(frame).toHaveAttribute("sandbox", "allow-scripts");
    expect(screen.getByLabelText("Download SVG image")).toHaveAttribute(
      "href",
      "/api/conversations/conv-1/workspace/checkout-flow.svg",
    );
    expect(screen.getByText("HTML").closest("a")).toHaveAttribute(
      "href",
      "/api/conversations/conv-1/workspace/checkout-flow.html",
    );
  });
});
