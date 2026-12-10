import { useRef, useState } from "react";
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
            <ChatDetailPanel pane="document"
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
          <ChatDetailPanel pane="document"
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

it("returns focus to the control that replaced an opener that left the page", async () => {
  function Example() {
    const [open, setOpen] = useState(false);
    const [room, setRoom] = useState(false);
    const toolbar = useRef<HTMLButtonElement>(null);
    return (
      <>
        {room ? (
          <button key="toolbar" ref={toolbar} type="button">문서 작업 열기</button>
        ) : (
          <button key="card" type="button" onClick={() => setOpen(true)}>문서 작업 카드</button>
        )}
        {open && (
          <ChatDetailPanel pane="document" title="문서 작업" closeLabel="닫기" returnFocus={() => toolbar.current}
            onClose={() => setOpen(false)}>
            <button type="button" onClick={() => setRoom(true)}>작업용 채팅방 만들기</button>
          </ChatDetailPanel>
        )}
      </>
    );
  }

  render(<Example />);
  const card = screen.getByRole("button", { name: "문서 작업 카드" });
  card.focus();
  fireEvent.click(card);
  const create = screen.getByRole("button", { name: "작업용 채팅방 만들기" });
  fireEvent.click(create);
  create.focus();
  fireEvent.keyDown(create, { key: "Escape" });
  await waitFor(() => expect(screen.getByRole("button", { name: "문서 작업 열기" })).toHaveFocus());
});

it("falls back to the room heading rather than the enclosing main", async () => {
  function Example() {
    const [open, setOpen] = useState(false);
    return (
      <main tabIndex={-1}>
        <h1 data-chat-room-heading tabIndex={-1}>납품 확인</h1>
        {!open && <button type="button" onClick={() => setOpen(true)}>출처 열기</button>}
        {open && (
          <ChatDetailPanel pane="document" title="출처" closeLabel="출처 닫기" onClose={() => setOpen(false)}>
            본문
          </ChatDetailPanel>
        )}
      </main>
    );
  }

  render(<Example />);
  const opener = screen.getByRole("button", { name: "출처 열기" });
  opener.focus();
  fireEvent.click(opener);
  fireEvent.click(screen.getByRole("button", { name: "출처 닫기" }));
  await waitFor(() => expect(screen.getByRole("heading", { name: "납품 확인" })).toHaveFocus());
});

it("keeps the same reader, scroll and keyboard focus while switching between the dock and the work grid", async () => {
  const grid = document.createElement("div");
  document.body.appendChild(grid);
  const preview = (docked: boolean) => (
    <WorkspaceGridHost.Provider value={grid}>
    <ChatDetailPanel pane="document" docked={docked} title="문서" closeLabel="문서 닫기" onClose={() => {}}>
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
