import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";
import { MarkdownContent as MarkdownContentImpl } from "./markdown-content.impl";

describe("markdown images", () => {
  it("does not load remote images from model output", () => {
    const { container } = render(
      <MarkdownContentImpl
        content={"![x](https://evil.example/p.gif?d=secret) ![ok](data:image/png;base64,AAAA)"}
      />,
    );
    const sources = Array.from(container.querySelectorAll("img")).map((img) => img.getAttribute("src"));
    expect(sources.some((src) => src?.startsWith("http"))).toBe(false);
    expect(container.textContent).toContain("[image: x]");
  });
});
