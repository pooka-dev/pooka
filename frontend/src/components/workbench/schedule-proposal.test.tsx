import inputContract from "../../../../backend/tests/fixtures/schedule/desktop-inputs.json";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode, useRef, useState } from "react";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { apiClient, ApiError } from "@/lib/api-client";
import {
  isScheduleComposerCandidate,
  ScheduleDraft,
  useScheduleComposer,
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

it("defaults to manual CAPTCHA handling and previews the selected web rule policy", async () => {
  vi.spyOn(apiClient, "get").mockResolvedValue([]);
  const post = vi.spyOn(apiClient, "post").mockResolvedValue({ id: "proposal" });
  draft("매일 오전 9시에 https://example.com 공지를 확인해 줘");
  fireEvent.change(screen.getByLabelText("예약 이름"), { target: { value: "공지 확인" } });
  const policy = screen.getByRole("combobox", { name: /CAPTCHA가 나타나면/ });
  expect(policy).toHaveValue("manual");
  fireEvent.change(policy, { target: { value: "skip" } });
  fireEvent.click(screen.getByRole("button", { name: "예약 미리보기" }));
  expect(await screen.findByText(/CAPTCHA가 나타나면 이번 회차를 건너뜁니다/)).toBeVisible();
  expect(post).toHaveBeenCalledWith(
    "/workbench/conversations/room/monitors/proposals",
    expect.objectContaining({ url: "https://example.com", skip_captcha: true }),
  );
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

function ScheduleInputHarness() {
  const schedule = useScheduleComposer();
  const [text, setText] = useState("");
  const draft = useRef("");
  return (
    <>
      {schedule.card}
      <section aria-label="Codex 실행 중 입력">
        <textarea aria-label="CLI 입력" value={text} onChange={(event) => {
          draft.current = event.target.value; setText(draft.current);
        }} />
        <button type="button" onClick={() => {
          const source = draft.current;
          void schedule.intercept(source, async () => "room", () => {
            if (draft.current === source) { draft.current = ""; setText(""); }
          });
        }}>
          예약 제안 보기
        </button>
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
      <ScheduleInputHarness />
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
        <ScheduleInputHarness />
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

it("loads previous-turn prompt, preselected sources, and runner choices for free-prompt schedules", async () => {
  const post = vi.spyOn(apiClient, "post").mockImplementation(async (path: string) => {
    if (path.endsWith("/schedule-draft-context")) {
      return {
        suggested_prompt: "이번 주 프로젝트 리스크를 3줄로 정리해줘",
        prompt_from_previous_turn: true,
        previous_turn_available: true,
        runner_notice: "API_RUNNER_SCHEDULE_UNSUPPORTED",
        default_engine: "claude",
        default_model: "claude-sonnet-4-5",
        default_effort: "medium",
        sources: [
          { id: "file-1", kind: "file", label: "notes.txt", detail: "현재 입력창 첨부", preselected: true },
          { id: "rule-1", kind: "web_rule", label: "거래처 공지", detail: "https://vendor.example", preselected: false },
        ],
        runners: [
          {
            engine: "claude",
            label: "Claude Code",
            location: "external",
            available: true,
            detail: "사용자 CLI 계정",
            destination: "Claude Code (Anthropic)",
            model: "claude-sonnet-4-5",
            default_effort: "medium",
            models: [
              { id: "claude-sonnet-4-5", label: "Claude Sonnet 4.5", efforts: ["low", "medium", "high"], default_effort: "medium" },
            ],
          },
          {
            engine: "local",
            label: "로컬 모델",
            location: "local",
            available: true,
            detail: "기기 내 모델 준비됨",
            destination: null,
            model: "llama3.2",
            default_effort: null,
            models: [{ id: "llama3.2", label: "llama3.2", efforts: [] }],
          },
        ],
      };
    }
    if (path.endsWith("/proposals")) return { id: "prompt-prop", next_due: "2027-01-04T09:00:00Z" };
    return null;
  });

  render(
    <QueryClientProvider client={new QueryClient()}>
      <ScheduleDraft
        room="room"
        text="이걸 매주 월요일 오전 9시에 예약해줘"
        recurrence={{ interval_minutes: 1440, timezone: "Asia/Seoul", at_time: "09:00", weekday: 0 }}
        attachmentIds={["file-1"]}
        onDone={vi.fn()}
        onCancel={vi.fn()}
      />
    </QueryClientProvider>,
  );

  expect(screen.getByLabelText(/^업무/u)).toHaveValue("prompt");
  expect(await screen.findByText("직전 채팅 요청에서 가져왔습니다.")).toBeVisible();
  expect(screen.getByLabelText("실행할 프롬프트")).toHaveValue("이번 주 프로젝트 리스크를 3줄로 정리해줘");
  expect(screen.getByText(/API 키 실행기는 예약 실행을 지원하지 않아/)).toBeVisible();
  expect(screen.getByRole("checkbox", { name: /notes\.txt/ })).toBeChecked();

  fireEvent.change(screen.getByLabelText("예약 이름"), { target: { value: "주간 리스크 요약" } });
  fireEvent.click(screen.getByRole("checkbox", { name: /Claude Code \(Anthropic\)으로 전송하는 데 동의/ }));
  fireEvent.click(screen.getByRole("button", { name: "예약 미리보기" }));

  await waitFor(() =>
    expect(post).toHaveBeenCalledWith(
      "/workbench/conversations/room/monitors/proposals",
      expect.objectContaining({
        name: "주간 리스크 요약",
        url: "",
        prompt_engine: "claude",
        prompt_model: "claude-sonnet-4-5",
        prompt_effort: "medium",
        allow_external: true,
        external_consent_destination: "Claude Code (Anthropic)",
        task: expect.objectContaining({
          kind: "prompt",
          instruction: "이번 주 프로젝트 리스크를 3줄로 정리해줘",
          source_file_ids: ["file-1"],
        }),
      }),
    ),
  );
});

it("offers an immediate ordinary-send fallback and dismisses cleanly on Escape", () => {
  vi.spyOn(apiClient, "post").mockResolvedValue({
    suggested_prompt: "주간 리포트 작성",
    prompt_from_previous_turn: false,
    previous_turn_available: false,
    sources: [],
    runners: [],
  });
  const onCancel = vi.fn();
  const onSendAsOrdinary = vi.fn();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ScheduleDraft
        room="room"
        text="매주 월요일 오전 9시에 주간 리포트 작성해줘"
        recurrence={{ interval_minutes: 1440, timezone: "Asia/Seoul", at_time: "09:00", weekday: 0 }}
        onSendAsOrdinary={onSendAsOrdinary}
        onDone={vi.fn()}
        onCancel={onCancel}
      />
    </QueryClientProvider>,
  );

  fireEvent.click(screen.getByRole("button", { name: "예약이 아니라 지금 바로 질문 보내기" }));
  expect(onCancel).toHaveBeenCalledTimes(1);
  expect(onSendAsOrdinary).toHaveBeenCalledTimes(1);

  fireEvent.keyDown(screen.getByRole("region", { name: "예약 제안" }), { key: "Escape" });
  expect(onCancel).toHaveBeenCalledTimes(2);
});

it("loads draft context cleanly under React StrictMode, ignores IME Escape, and handles empty text", async () => {
  const post = vi
    .spyOn(apiClient, "post")
    .mockRejectedValueOnce(new Error("일시적 오류"))
    .mockResolvedValue({
      suggested_prompt: "",
      prompt_from_previous_turn: false,
      previous_turn_available: false,
      default_engine: "claude",
      default_model: "claude-sonnet-4-5",
      default_effort: "medium",
      sources: [
        {
          id: "web-unbaselined",
          kind: "web_rule",
          label: "미수집 포털",
          detail: "https://portal.example",
          preselected: false,
          has_baseline: false,
        },
      ],
      runners: [
        {
          engine: "claude",
          label: "Claude Code",
          location: "external",
          available: true,
          detail: "사용자 CLI 계정",
          destination: "Claude Code (Anthropic)",
          model: "claude-sonnet-4-5",
          default_effort: "medium",
          models: [
            {
              id: "claude-sonnet-4-5",
              label: "Claude Sonnet 4.5",
              efforts: ["low", "medium", "high"],
              default_effort: "medium",
            },
          ],
        },
      ],
    });
  const onCancel = vi.fn();
  render(
    <StrictMode>
      <QueryClientProvider client={new QueryClient()}>
        <ScheduleDraft room="room" onDone={vi.fn()} onCancel={onCancel} />
      </QueryClientProvider>
    </StrictMode>,
  );

  // StrictMode aborts the first mount's call and succeeds on the second mount with empty text (not "예약").
  await waitFor(() =>
    expect(screen.getByRole("checkbox", { name: /미수집 포털/ })).toBeDisabled(),
  );
  expect(screen.getByLabelText("실행할 프롬프트")).toHaveValue("");
  expect(post).toHaveBeenCalledWith(
    "/workbench/conversations/room/monitors/schedule-draft-context",
    { text: "", attachment_ids: [] },
    expect.objectContaining({ signal: expect.any(AbortSignal) }),
  );

  // IME composing Escape and Escape on a select element must not dismiss the draft.
  const region = screen.getByRole("region", { name: "예약 제안" });
  expect(region).toHaveAttribute("data-unsaved-draft", "true");
  fireEvent.keyDown(region, { key: "Escape", isComposing: true });
  fireEvent.keyDown(region, { key: "Escape", keyCode: 229 });
  fireEvent.keyDown(screen.getByLabelText(/^업무/u), { key: "Escape" });
  expect(onCancel).not.toHaveBeenCalled();

  // Plain prose mentioning "수정" routes to prompt, while workbook cell edits route to modify.
  expect(screen.getByLabelText(/^업무/u)).toHaveValue("prompt");
});

it.each([
  ["매주 월요일 오전 9시에 코드 수정 방향을 정리해줘", "prompt"],
  ["매일 오전 9시에 엑셀 장부 B4 셀을 수정해줘", "modify"],
  ["매일 오전 9시에 등록해줘", "prompt"],
])("distinguishes prose modification from workbook modification for %s", (text, expected) => {
  vi.spyOn(apiClient, "get").mockResolvedValue([]);
  vi.spyOn(apiClient, "post").mockResolvedValue({
    suggested_prompt: text,
    prompt_from_previous_turn: false,
    previous_turn_available: false,
    sources: [],
    runners: [],
  });
  draft(text);
  expect(screen.getByLabelText(/^업무/u)).toHaveValue(expected);
});

it("enforces the 32,000-char limit and FE/BE parity on schedule candidates", () => {
  expect(isScheduleComposerCandidate("매일 오전 9시에 " + "가".repeat(32000) + " 정리해줘")).toBe(false);
  expect(isScheduleComposerCandidate("  매일 오전 9시에 " + "가".repeat(31985) + " 정리해줘  ")).toBe(true);
  expect(isScheduleComposerCandidate("```foo```\n매주 월요일 오전 9시에 예약해줘")).toBe(true);
  expect(isScheduleComposerCandidate("```md\n```foo```\n매주 월요일 오전 9시에 예약해줘")).toBe(false);
  expect(isScheduleComposerCandidate("``````\n매주 월요일 오전 9시에 예약해줘")).toBe(false);
  expect(isScheduleComposerCandidate("매일 오전 9시에 출근하는 직원 명단 알려줘")).toBe(false);
  expect(isScheduleComposerCandidate("매주 월요일 9시에 주간 보고 써줘")).toBe(true);
  expect(isScheduleComposerCandidate("매일 오전 9시에 추측하지 말고 정리해줘")).toBe(true);
  expect(isScheduleComposerCandidate("매일 9시 알람 꺼줘")).toBe(false);
  expect(isScheduleComposerCandidate("오후 3:30에 매일 알람을 울려줘")).toBe(true);
  expect(isScheduleComposerCandidate("평일 오전 9시에 알람 울려줘")).toBe(true);
  expect(isScheduleComposerCandidate("매일 오전 9시에 알람 설정하는 법 알려줘")).toBe(false);
  expect(isScheduleComposerCandidate("오후 3:30에 매일 기상알람 울려줘")).toBe(true);
  expect(isScheduleComposerCandidate("내일 오전 9시에, 알림을 울려줘")).toBe(true);
  expect(isScheduleComposerCandidate("내일 오전 9시. 알림을 울려줘")).toBe(true);
  expect(isScheduleComposerCandidate("내일 오전 9시에 한 번만 PR 줘")).toBe(true);
  expect(isScheduleComposerCandidate("매일 오전 9시에 보고서 정리해줘\n알람 설정하는 법도 알려줘")).toBe(false);
});

it("hides the previous-turn hint once the user edits the prompt instruction", async () => {
  vi.spyOn(apiClient, "post").mockResolvedValue({
    suggested_prompt: "이전 질문 본문",
    prompt_from_previous_turn: true,
    previous_turn_available: true,
    sources: [],
    runners: [],
  });
  draft("이걸 매주 월요일 오전 9시에 예약해줘");
  expect(await screen.findByText("직전 채팅 요청에서 가져왔습니다.")).toBeVisible();
  fireEvent.change(screen.getByLabelText("실행할 프롬프트"), { target: { value: "직접 수정한 지시" } });
  expect(screen.queryByText("직전 채팅 요청에서 가져왔습니다.")).toBeNull();
});
