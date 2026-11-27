import { describe, expect, it } from "vitest";

import type { MonitorView, RunDetail, RunView, ScheduleOccurrence } from "./contract";
import {
  countByDay,
  MIN_SLOT_MINUTES,
  occurrencesFromCurrentApi,
  toDayTimeline,
  toHistoryBars,
  toStepItems,
  zonedParts,
} from "./adapters";
import { describeScheduleStatus } from "./status";

const room = { id: "room-1", title: "주간 업무 정리" };

function occurrence(overrides: Partial<ScheduleOccurrence>): ScheduleOccurrence {
  return {
    rule_id: "rule-1",
    room,
    occurrence: "2026-11-26T00:30:00+00:00",
    planned_at: "2026-11-26T00:30:00+00:00",
    timezone: "Asia/Seoul",
    run_id: null,
    status: "PLANNED",
    started_at: null,
    finished_at: null,
    ...overrides,
  };
}

function run(id: string, status: string, created_at: string): RunView {
  return {
    id,
    status,
    created_at,
    summary: "",
    source_url: "https://portal.example.com",
    source_file_id: null,
  };
}

describe("schedule status", () => {
  it("maps login wait to the attention group with a warning chip", () => {
    expect(describeScheduleStatus("WAITING_AUTH")).toEqual({
      group: "attention",
      tone: "warning",
      label: "로그인 대기",
    });
  });

  it("keeps an unknown code visible on a neutral chip", () => {
    expect(describeScheduleStatus("CANVAS_READY")).toMatchObject({
      tone: "neutral",
      label: "CANVAS_READY",
      unknown: true,
    });
  });
});

describe("zonedParts", () => {
  it("reads the date and minutes in the rule zone, not UTC", () => {
    // 2026-11-25 23:00 UTC is 2026-11-26 08:00 in Seoul.
    expect(zonedParts("2026-11-25T23:00:00Z", "Asia/Seoul")).toEqual({
      date: "2026-11-26",
      minutes: 480,
    });
  });
});

describe("toDayTimeline", () => {
  it("groups one day's occurrences by rule in the rule zone and sizes slots by run time", () => {
    const rows = toDayTimeline(
      [
        occurrence({
          run_id: "run-1",
          status: "CHANGED",
          started_at: "2026-11-26T00:30:04+00:00",
          finished_at: "2026-11-26T01:01:22+00:00",
        }),
        occurrence({
          rule_id: "rule-2",
          occurrence: "2026-11-25T23:00:00+00:00",
          planned_at: "2026-11-25T23:00:00+00:00",
          status: "WAITING_AUTH",
        }),
        occurrence({ planned_at: "2026-11-27T00:30:00+00:00", occurrence: "next" }),
      ],
      "2026-11-26",
      { "rule-1": "주간 가격표 요약", "rule-2": "신규 입찰 공고 수집" },
    );

    const [login, prices] = rows;
    expect(rows.map((row) => row.label)).toEqual(["신규 입찰 공고 수집", "주간 가격표 요약"]);
    expect(prices?.slots).toHaveLength(1);
    expect(prices?.slots[0]).toMatchObject({ startMinutes: 570, durationMinutes: 32 });
    expect(login?.slots[0]).toMatchObject({
      startMinutes: 480,
      durationMinutes: MIN_SLOT_MINUTES,
    });
    expect(login?.slots[0]?.status.group).toBe("attention");
  });
});

describe("countByDay", () => {
  it("counts attention occurrences per local day", () => {
    expect(
      countByDay([
        occurrence({ status: "WAITING_AUTH" }),
        occurrence({ status: "CHANGED" }),
        occurrence({ planned_at: "2026-11-27T00:30:00+00:00" }),
      ]),
    ).toEqual({
      "2026-11-26": { total: 2, attention: 1 },
      "2026-11-27": { total: 1, attention: 0 },
    });
  });
});

describe("toHistoryBars", () => {
  it("orders bars oldest to newest, pads the left and excludes live runs from the rate", () => {
    const summary = toHistoryBars(
      [
        run("c", "RUNNING", "2026-11-26T00:30:00Z"),
        run("b", "WAITING_AUTH", "2026-11-25T00:30:00Z"),
        run("a", "CHANGED", "2026-11-24T00:30:00Z"),
      ],
      5,
    );
    expect(summary.bars.map((bar) => bar.key)).toEqual(["empty-0", "empty-1", "a", "b", "c"]);
    expect(summary).toMatchObject({ success: 1, attention: 1, neutral: 0, rate: 50 });
  });

  it("reports no rate when nothing has finished", () => {
    expect(toHistoryBars([], 3).rate).toBeNull();
  });
});

describe("occurrencesFromCurrentApi", () => {
  it("uses next_due as the planned slot until the backend serves occurrences", () => {
    const rule = {
      id: "rule-1",
      enabled: true,
      next_due: "2026-11-27T00:30:00+00:00",
      timezone: "Asia/Seoul",
      room,
    } as MonitorView & { room: typeof room };
    const items = occurrencesFromCurrentApi([rule], {
      "rule-1": [run("a", "CHANGED", "2026-11-26T00:30:00Z")],
    });
    expect(items.map((item) => [item.status, item.run_id])).toEqual([
      ["CHANGED", "a"],
      ["PLANNED", null],
    ]);
  });
});

describe("toStepItems", () => {
  it("attaches the failure guess only to the step where the run stopped", () => {
    const detail = {
      ...run("a", "SCOPE_MISMATCH", "2026-11-25T06:00:00Z"),
      steps: [
        {
          key: "open",
          status: "done",
          started_at: "2026-11-25T06:00:00Z",
          finished_at: "2026-11-25T06:00:02Z",
          location: "device",
          outputs: [],
          model_calls: 0,
        },
        {
          key: "read",
          status: "stopped",
          started_at: "2026-11-25T06:00:02Z",
          finished_at: null,
          location: "device",
          outputs: [],
          model_calls: 0,
        },
      ],
      failure: {
        stopped_step: "read",
        screenshot_file_id: "shot-1",
        captured_at: "2026-11-25T06:01:12Z",
        guess: {
          text: "견적표가 아래로 옮겨진 것 같아요.",
          evidence: "표 머리글",
          engine: "vlm",
          on_device: true,
        },
      },
    } satisfies RunDetail;

    const steps = toStepItems(detail);
    expect(steps.map((step) => [step.title, step.seconds, Boolean(step.failure)])).toEqual([
      ["포털 열기", 2, false],
      ["가격표 읽기", null, true],
    ]);
  });
});
