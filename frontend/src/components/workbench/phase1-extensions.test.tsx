import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { PseudonymPreviewText } from "./pseudonym-hover";
import {
  extractSlashQuery,
  SkillChipBar,
  SlashSkillPalette,
  stripTrailingSlashToken,
} from "./slash-skill-palette";

describe("Phase 1 skills & pseudonym preview", () => {
  it("extracts and strips slash queries cleanly", () => {
    expect(extractSlashQuery("/pp")).toBe("pp");
    expect(extractSlashQuery("hello /doc")).toBe("doc");
    expect(extractSlashQuery("https://example.com/path")).toBeNull();
    expect(stripTrailingSlashToken("hello /doc")).toBe("hello ");
  });

  it("filters enabled skills, shows empty message, and hides skills on text-only runners", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    const skills = [
      {
        id: "officecli-pptx",
        name: "PowerPoint",
        description: "Create decks",
        source: "bundled",
        enabled: true,
        status: "available" as const,
        toggle_readonly: false,
      },
    ];

    const { rerender } = render(
      <SlashSkillPalette
        query="pp"
        skills={skills}
        supportsSkills={true}
        activeIndex={0}
        onSelectSkill={onSelect}
      />,
    );
    await user.click(screen.getByRole("option", { name: /officecli-pptx/ }));
    expect(onSelect).toHaveBeenCalledWith(skills[0]);

    rerender(
      <SlashSkillPalette
        query="없는이름"
        skills={skills}
        supportsSkills={true}
        activeIndex={0}
        onSelectSkill={onSelect}
      />,
    );
    expect(screen.getByText("일치하는 스킬이나 명령이 없습니다")).toBeInTheDocument();

    rerender(
      <SlashSkillPalette
        query="pp"
        skills={skills}
        supportsSkills={false}
        activeIndex={0}
        onSelectSkill={onSelect}
      />,
    );
    expect(screen.getByText("일치하는 스킬이나 명령이 없습니다")).toBeInTheDocument();
  });

  it("marks unavailable skill chips and allows removing them", async () => {
    const user = userEvent.setup();
    const onRemove = vi.fn();
    render(
      <SkillChipBar
        chips={[{ id: "officecli-pptx", name: "PowerPoint" }]}
        enabledSkillIds={new Set(["officecli-pptx"])}
        supportsSkills={false}
        onRemove={onRemove}
      />,
    );
    expect(screen.getAllByText(/이 실행기에서는 스킬을 쓸 수 없습니다/).length).toBeGreaterThan(0);
    await user.click(screen.getByRole("button", { name: /PowerPoint/ }));
    expect(onRemove).toHaveBeenCalledWith("officecli-pptx");
  });

  it("shows pseudonym tooltip when enabled and renders plain text when disabled", async () => {
    const user = userEvent.setup();
    const entries = [{ token: "[P1#a7c2]", original: "김민지", kind: "PER" }];
    const { rerender } = render(
      <PseudonymPreviewText text="담당자 김민지 확인" entries={entries} enabled={true} />,
    );
    const hit = screen.getByRole("button", { name: /AI에게는 \[P1#a7c2\]로 보냈습니다/ });
    expect(hit).toHaveTextContent("김민지");
    expect(hit).not.toHaveAttribute("title");
    expect(hit.className).toContain("decoration-dotted");
    await user.hover(hit);
    expect(await screen.findByRole("tooltip")).toHaveTextContent("AI에게는 [P1#a7c2]로 보냈습니다");

    rerender(
      <PseudonymPreviewText text="담당자 김민지 확인" entries={entries} enabled={false} />,
    );
    expect(screen.queryByRole("button", { name: /AI에게는/ })).not.toBeInTheDocument();
    expect(screen.getByText("담당자 김민지 확인").querySelector(".decoration-dotted")).toBeNull();
  });

});
