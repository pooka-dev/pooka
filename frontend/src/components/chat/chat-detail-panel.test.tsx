import { useState } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";
import { WorkspaceGridHost } from "@/components/layout/workspace-grid";
import { ChatDetailPanel } from "./chat-detail-panel";

it.each([false, true])(
  "returns focus when an open reading panel closes (docked=%s)",
  async (docked) => {
    function Example() {
      const [open, setOpen] = useState(false);
      return (
        <>
          <button type="button" onClick={() => setOpen(true)}>
            원문 열기
          </button>
          {open && (
            <ChatDetailPanel
              docked={docked}
              title="납품 일정 공지"
              closeLabel="원문 닫기"
              onClose={() => setOpen(false)}
              width={360}
            >
              원문 내용
            </ChatDetailPanel>
          )}
        </>
      );
    }

    render(<Example />);
    const opener = screen.getByRole("button", { name: "원문 열기" });
    opener.focus();
    fireEvent.click(opener);
    const role = "complementary";
    const panel = screen.getByRole(role, { name: "납품 일정 공지" });
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: "납품 일정 공지" })).toHaveFocus(),
    );
    if (docked) expect(panel).toHaveStyle({ width: "360px" });

    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    expect(screen.queryByRole(role, { name: "납품 일정 공지" })).toBeNull();
    await waitFor(() => expect(opener).toHaveFocus());
  },
);

it("returns to the latest opener when a second reading item replaces the first", async () => {
  function Example() {
    const [invoker, setInvoker] = useState<HTMLButtonElement | null>(null);
    return (
      <>
        {["첫 번째 출처", "두 번째 출처"].map((title) => (
          <button key={title} type="button" onClick={(event) => setInvoker(event.currentTarget)}>
            {title}
          </button>
        ))}
        {invoker && (
          <ChatDetailPanel
            docked
            invoker={invoker}
            title="출처"
            closeLabel="출처 닫기"
            onClose={() => setInvoker(null)}
          >
            본문
          </ChatDetailPanel>
        )}
      </>
    );
  }

  render(<Example />);
  fireEvent.click(screen.getByRole("button", { name: "첫 번째 출처" }));
  const latest = screen.getByRole("button", { name: "두 번째 출처" });
  fireEvent.click(latest);
  fireEvent.click(screen.getByRole("button", { name: "출처 닫기" }));
  await waitFor(() => expect(latest).toHaveFocus());
});

it("keeps the same reader, scroll and keyboard focus while switching between the dock and the work grid", async () => {
  const grid = document.createElement("div");
  document.body.appendChild(grid);
  const preview = (docked: boolean) => (
    <WorkspaceGridHost.Provider value={grid}>
    <ChatDetailPanel docked={docked} title="문서" closeLabel="문서 닫기" onClose={() => {}}>
      <div role="region" aria-label="미리보기" className="overflow-auto">
        <button type="button">원문 정보</button>
        <video title="첨부 영상" controls>
          <track kind="captions" srcLang="ko" src="/test-captions.vtt" />
        </video>
      </div>
    </ChatDetailPanel>
    </WorkspaceGridHost.Provider>
  );
  const { rerender, unmount } = render(preview(true));
  const reader = screen.getByRole("region", { name: "미리보기" });
  const action = screen.getByRole("button", { name: "원문 정보" });
  const player = screen.getByTitle("첨부 영상");
  reader.scrollTop = 120;
  action.focus();

  rerender(preview(false));
  expect(grid).toContainElement(reader);
  expect(screen.queryByRole("dialog")).toBeNull();
  await waitFor(() => expect(action).toHaveFocus());
  expect(screen.getByTitle("첨부 영상")).toBe(player);
  expect(reader.scrollTop).toBe(120);

  rerender(preview(true));
  expect(screen.getByRole("complementary", { name: "문서" })).toContainElement(reader);
  await waitFor(() => expect(action).toHaveFocus());
  expect(screen.getByTitle("첨부 영상")).toBe(player);
  expect(reader.scrollTop).toBe(120);
  unmount();
  grid.remove();
});
