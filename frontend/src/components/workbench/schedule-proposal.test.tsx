import inputContract from "../../../../backend/tests/fixtures/schedule/desktop-inputs.json";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { apiClient, ApiError } from "@/lib/api-client";
import { useCliFollowup } from "./cli-followup";
import {
  isScheduleComposerCandidate,
  ScheduleDraft,
  useScheduleComposer,
  useScheduleFallback,
  ordinaryScheduleNotice,
} from "./schedule-proposal";

afterEach(() => vi.restoreAllMocks());

const checklist = "매주 금요일 4시에 이 방에 마감 체크리스트를 올려 줘.";
const recurrence = { interval_minutes: 1440, timezone: "Asia/Seoul", at_time: "04:00", weekday: 4 };

function draft(text: string) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <ScheduleDraft
        room="room"
        text={text}
        recurrence={recurrence}
        onDone={vi.fn()}
        onCancel={vi.fn()}
      />
    </QueryClientProvider>,
  );
}

it.each([
  [checklist, true],
  ["내일 한 번만 오전 9시에 알려줘", true],
  ["내일 오전 9시에 알람을 한 번만 울려줘", true],
  ["내일 오전 9시에 알람을 울려줘\n내용은 회의 시작", true],
  ["10분마다 작업 폴더를 동기화해 줘", true],
  ["매일 오전 9시에 알람 설정하는 방법을 설명해줘", false],
  ["매일 발생하는 오류의 원인을 알려줘", false],
  ["1분마다 고정 알림을 예약해", true],
  ["예문: 매주 금요일 4시에 마감 체크리스트를 이 방에 올려 줘", false],
  ["과거 요청: 내일 아침 9시에 알림 예약해줘", false],
  ["대화 기록：1분마다 고정 알림을 예약해", false],
  ["매일 오전 9시에 알람 설정해줘", true],
  ["매주 금요일 4시에 마감 체크리스트를 이 방에 올려 줘", true],
  ["내일 9시에 한 번만 알려줘", true],
  ["내일 오전 9시에 딱 한 번 알림 예약해줘", true],
  ["내일 9시에 회의 알림을 예약해줘", true],
  ["내일 9시에 회의 시작을 알려줘", true],
  ["내일 9시에 회의가 있는지 알려줘", false],
  ["내일 9시에 현재 가격을 알려줘", false],
  ["내일 아침 9시에 알려줘", true],
  ["내일 아침 9시에 알림 예약해줘", true],
  ["내일 아침 아홉 시에 알림을 보내 주세요", true],
  ["내일 아침 9시에 알려줘?", false],
  ["“내일 아침 9시에 알림 예약해줘”라는 문장을 번역해줘", false],
  ["> " + checklist, false],
  ["알림 예약하는 방법 알려줘", false],
  ["내일 아침 9시에 알림 예약하지 마", false],
  ["내일 아침 9시에 비가 올지 알려줘", false],
  ["오늘 뉴스 알려줘", false],
  ["문서를 확인해줘", false],
])("routes direct scheduling requests from %s", (input, expected) => {
  expect(isScheduleComposerCandidate(input as string)).toBe(expected);
});

it.each([
  ["매일 오전 9시에 알려줘", "reminder"],
  ["매주 금요일 오후 세 시에 알려 주세요", "reminder"],
  ["매일 오전 9시에 거래처 공지 변경을 알려줘", "web"],
  ["매일 오전 9시에 거래처 알림 페이지를 확인해줘", "web"],
  ["매주 금요일에 사이트의 체크리스트를 확인해줘", "web"],
  ["매일 오전 9시에 첨부 체크리스트를 요약해줘", "summary"],
  ["매일 오전 9시에 https://example.com 알림을 확인해 줘", "web"],
  [checklist, "checklist"],
  ["매일 오전 9시에 이 방에 마감 공지를 올려 줘", "reminder"],
  ["매일 오전 9시에 거래처 알림을 확인해줘", "web"],
  ["1분마다 고정 알림을 예약해", "reminder"],
  ["매일 9시에 알림을 예약", "reminder"],
  ["1분마다 거래처 페이지 확인을 예약해", "web"],
  ["매주 금요일 4시에 마감 체크리스트를 이 방에 올려 줘", "checklist"],
  ["매일 9시에 알람을 보내줘", "reminder"],
])("selects the task for %s", (text, kind) => {
  vi.spyOn(apiClient, "get").mockResolvedValue([]);
  draft(text);
  expect(screen.getByLabelText(/^업무/u)).toHaveValue(kind);
});

it("previews exactly the fixed items and server-projected next run in the schedule timezone", async () => {
  const next = "2026-11-26T19:00:00Z";
  const post = vi.spyOn(apiClient, "post").mockResolvedValue({ id: "proposal", next_due: next });
  draft(checklist);
  fireEvent.change(screen.getByLabelText("예약 이름"), { target: { value: "마감" } });
  const field = screen.getByLabelText("체크리스트 항목");
  fireEvent.change(field, { target: { value: " 재고 확인\n\n송장 대조\n출고 확인 " } });
  fireEvent.click(screen.getByRole("button", { name: "예약 미리보기" }));
  const list = await screen.findByRole("list", { name: "게시할 체크리스트" });
  expect(
    within(list)
      .getAllByRole("listitem")
      .map((el) => el.textContent),
  ).toEqual(["재고 확인", "송장 대조", "출고 확인"]);
  expect(post).toHaveBeenCalledTimes(1);
  expect(post).toHaveBeenCalledWith(
    "/workbench/conversations/room/monitors/proposals",
    expect.objectContaining({
      weekday: 4,
      at_time: "04:00",
      task: expect.objectContaining({
        kind: "checklist",
        items: ["재고 확인", "송장 대조", "출고 확인"],
        instruction: "마감",
      }),
    }),
  );
  const formatted = new Date(next).toLocaleString("ko", {
    timeZone: recurrence.timezone,
    timeZoneName: "short",
  });
  expect(screen.getByText(formatted)).toHaveAttribute("datetime", next);
  vi.spyOn(apiClient, "delete").mockResolvedValue(null);
  fireEvent.click(screen.getByRole("button", { name: "다시 편집" }));
  expect(await screen.findByLabelText("체크리스트 항목")).toHaveValue(
    " 재고 확인\n\n송장 대조\n출고 확인 ",
  );
});

it.each([
  ["   \n", "1개부터 20개"],
  [Array.from({ length: 21 }, (_, i) => String(i)).join("\n"), "1개부터 20개"],
  ["가".repeat(161), "160자 이내"],
])("preserves the raw items when their size is invalid", async (input, message) => {
  const post = vi.spyOn(apiClient, "post");
  draft(checklist);
  fireEvent.change(screen.getByLabelText("예약 이름"), { target: { value: "마감" } });
  const field = screen.getByLabelText("체크리스트 항목");
  fireEvent.change(field, { target: { value: input } });
  fireEvent.click(screen.getByRole("button", { name: "예약 미리보기" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(message);
  expect(field).toHaveValue(input);
  expect(post).not.toHaveBeenCalled();
});

function FollowupHarness() {
  const schedule = useScheduleComposer();
  const [text, setText] = useState("");
  const draft = useRef("");
  const fallback = useScheduleFallback(text);
  const flow = useCliFollowup({
    endpoint: "/unused",
    enabled: true,
    getText: () => draft.current,
    setText: (value) => { draft.current = value; setText(value); },
    onSchedule: (source, clear) => schedule.intercept(source, async () => "room", clear),
  });
  return (
    <>
      {schedule.card}
      <section aria-label="Codex 실행 중 입력">
        <textarea aria-label="CLI 입력" value={text} onChange={(event) => {
          draft.current = event.target.value; setText(draft.current);
        }} />
        <button type="button" disabled={flow.waiting}
          onClick={() => void flow.send(fallback.onOrdinary(), fallback.ordinary ? text : undefined)}>
          {fallback.ordinary ? "일반 추가 입력 보내기" : "예약 제안 보기"}
        </button>
        {fallback.ordinary && <p role="status">{ordinaryScheduleNotice}</p>}
      </section>
    </>
  );
}

it.each([
  "내일 아침 9시에 알려줘",
  "내일 아침 9시에 알림 예약해줘",
  "내일 9시에 한 번만 알려줘",
  "내일 오전 9시에 딱 한 번 알림 예약해줘",
  "내일 9시에 회의 알림을 예약해줘",
])("keeps the follow-up intact and displays the one-off decision for %s", async (text) => {
  const post = vi
    .spyOn(apiClient, "post")
    .mockResolvedValue({ status: "unsupported_once", recurrence: null });
  const send = vi.spyOn(globalThis, "fetch");
  render(
    <QueryClientProvider client={new QueryClient()}>
      <FollowupHarness />
    </QueryClientProvider>,
  );
  const liveInput = screen.getByRole("region", { name: "Codex 실행 중 입력" });
  const field = within(liveInput).getByLabelText("CLI 입력");
  fireEvent.change(field, { target: { value: text } });
  fireEvent.click(within(liveInput).getByRole("button", { name: "예약 제안 보기" }));
  expect(await screen.findByRole("status")).toHaveTextContent("일회성 예약은 등록되지 않았습니다.");
  expect(field).toHaveValue(text);
  expect(screen.queryByRole("region", { name: "예약 제안" })).toBeNull();
  expect(post).toHaveBeenCalledTimes(1);
  expect(post).toHaveBeenCalledWith(
    "/workbench/conversations/room/monitors/schedule-detection",
    expect.objectContaining({ text }),
  );
  expect(send).not.toHaveBeenCalled();
});

it.each(["confirmed", "edited", "cancelled", "failed"])(
  "preserves the follow-up until its own unchanged request is confirmed (%s)",
  async (mode) => {
    const text = "매일 오전 9시에 알려줘";
    const send = vi.spyOn(globalThis, "fetch");
    vi.spyOn(apiClient, "post").mockImplementation(async (path: string) => {
      if (path.endsWith("/schedule-detection")) return { status: "proposal", recurrence };
      if (path.endsWith("/proposals")) return { id: "proposal", next_due: "2027-01-01T09:00:00Z" };
      if (mode === "failed") throw new Error("예약을 확정하지 못했습니다.");
      return null;
    });
    render(
      <QueryClientProvider client={new QueryClient()}>
        <FollowupHarness />
      </QueryClientProvider>,
    );
    const input = screen.getByLabelText("CLI 입력");
    fireEvent.change(input, { target: { value: text } });
    fireEvent.click(screen.getByRole("button", { name: "예약 제안 보기" }));
    const title = await screen.findByLabelText("예약 이름");
    if (mode === "cancelled") {
      fireEvent.click(screen.getByRole("button", { name: "취소" }));
      await waitFor(() => expect(screen.queryByLabelText("예약 이름")).toBeNull());
    } else {
      fireEvent.change(title, { target: { value: "아침" } });
      fireEvent.click(screen.getByRole("button", { name: "예약 미리보기" }));
      const confirm = await screen.findByRole("button", { name: "예약 확정" });
      if (mode === "edited") fireEvent.change(input, { target: { value: "새로운 초안" } });
      fireEvent.click(confirm);
      if (mode === "failed") await screen.findByRole("alert");
      else await screen.findByText("POOKA에 예약을 등록했습니다.");
    }
    expect(input).toHaveValue(mode === "confirmed" ? "" : mode === "edited" ? "새로운 초안" : text);
    expect(send).not.toHaveBeenCalled();
  },
);

it.each(inputContract)(
  "matches the shared backend input contract for $text",
  ({ text, status, kind }) => {
    expect(isScheduleComposerCandidate(text)).toBe(status !== "ordinary");
    if (!kind) return;
    vi.spyOn(apiClient, "get").mockResolvedValue([]);
    draft(text);
    expect(screen.getByLabelText(/^업무/u)).toHaveValue(kind);
  },
);

it("requires a separate explicit follow-up after the backend declines the local suggestion", async () => {
  const text = "매일 오전 9시에 알려줘";
  const post = vi
    .spyOn(apiClient, "post")
    .mockResolvedValue({ status: "ordinary", recurrence: null });
  const send = vi
    .spyOn(globalThis, "fetch")
    .mockResolvedValue(new Response(JSON.stringify({ queued: true, preview: text })));
  render(
    <QueryClientProvider client={new QueryClient()}>
      <FollowupHarness />
    </QueryClientProvider>,
  );
  const input = screen.getByLabelText("CLI 입력");
  fireEvent.change(input, { target: { value: text } });
  const detect = () => fireEvent.click(screen.getByRole("button", { name: "예약 제안 보기" }));
  detect();
  await screen.findByText("예약 요청으로 해석하지 못했습니다.");
  expect(send).not.toHaveBeenCalled();
  expect(input).toHaveValue(text);
  fireEvent.change(input, { target: { value: "새 입력" } });
  expect(screen.queryByText("예약 요청으로 해석하지 못했습니다.")).toBeNull();
  fireEvent.change(input, { target: { value: text } });
  expect(screen.queryByRole("button", { name: "일반 추가 입력 보내기" })).toBeNull();
  detect();
  fireEvent.click(await screen.findByRole("button", { name: "일반 추가 입력 보내기" }));
  await waitFor(() => expect(input).toHaveValue(""));
  expect(send).toHaveBeenCalledTimes(1);
  expect(post).toHaveBeenCalledTimes(2);
});

it("keeps the original input and obtains a fresh preview when the first occurrence has passed", async () => {
  const earlier = "2027-01-01T00:00:00Z",
    later = "2027-01-08T00:00:00Z";
  const post = vi
    .spyOn(apiClient, "post")
    .mockResolvedValueOnce({ id: "old", next_due: earlier })
    .mockRejectedValueOnce(
      new ApiError(409, "첫 실행 시각을 다시 확인해야 합니다. 새 예약 제안을 검토하세요."),
    )
    .mockResolvedValueOnce({ id: "new", next_due: later })
    .mockResolvedValueOnce(null);
  const remove = vi.spyOn(apiClient, "delete").mockResolvedValue(null);
  draft(checklist);
  fireEvent.change(screen.getByLabelText("예약 이름"), { target: { value: "마감" } });
  fireEvent.change(screen.getByLabelText("체크리스트 항목"), { target: { value: "재고 확인" } });
  fireEvent.click(screen.getByRole("button", { name: "예약 미리보기" }));
  fireEvent.click(await screen.findByRole("button", { name: "예약 확정" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("첫 실행 시각을 다시 확인");
  expect(screen.getByRole("button", { name: "예약 확정" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "다시 편집" }));
  expect(await screen.findByLabelText("체크리스트 항목")).toHaveValue("재고 확인");
  expect(screen.getByLabelText("예약 이름")).toHaveValue("마감");
  expect(remove).toHaveBeenCalledWith("/workbench/conversations/room/monitors/proposals/old");
  fireEvent.click(screen.getByRole("button", { name: "예약 미리보기" }));
  const confirm = await screen.findByRole("button", { name: "예약 확정" });
  expect(document.querySelector("time")).toHaveAttribute("datetime", later);
  fireEvent.click(confirm);
  await waitFor(() =>
    expect(post).toHaveBeenLastCalledWith(
      "/workbench/conversations/room/monitors/proposals/new/confirm",
    ),
  );
});
