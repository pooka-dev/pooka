import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { apiClient } from "@/lib/api-client";
import { MonitorPanel } from "./monitor-panel";
import { monitorStatusGuidance, monitorStatusLabel } from "./monitor-status";

afterEach(() => vi.restoreAllMocks());

// Run statuses that end without any outbound summary and keep the previous baseline.
const blocked = [
  "SCOPE_MISMATCH",
  "EXTERNAL_CONSENT_REQUIRED",
  "RULES_ONLY_FREE_TEXT",
  "SUMMARY_LEASE_SHORT",
  "SUMMARY_REVOKED",
];

it.each(blocked)("labels %s and says what to do next", (code) => {
  expect(monitorStatusLabel(code)).not.toBe(code);
  expect(monitorStatusGuidance(code)).toMatch(/[가-힣]/);
});

it("points rules-only and scope blocks at the action that resolves them", () => {
  expect(monitorStatusGuidance("RULES_ONLY_FREE_TEXT")).toContain("기기 내 요약 엔진");
  expect(monitorStatusGuidance("RULES_ONLY_FREE_TEXT")).toContain("NER 프로필");
  expect(monitorStatusGuidance("SCOPE_MISMATCH")).toContain("예약을 수정");
});

it("keeps finished runs without guidance and unknown codes visible as sent", () => {
  expect(monitorStatusGuidance("CHANGED")).toBeUndefined();
  expect(monitorStatusLabel("CHANGED")).toBe("변경 감지");
  expect(monitorStatusLabel("NEW_BACKEND_CODE")).toBe("NEW_BACKEND_CODE");
});

it.each([
  ["Asia/Seoul", "Asia/Seoul"],
  ["posixrules", "UTC"],
])("shows run labels and the occurrence time for %s", async (timezone, displayedZone) => {
  const rule = {
    id: "r1",
    name: "구매 공지",
    url: "https://vendor.example/notices",
    selector: "main",
    interval_minutes: 60,
    timezone,
    enabled: true,
    next_due: null,
    missed_count: 0,
    last_status: "RULES_ONLY_FREE_TEXT",
  };
  const run = {
    id: "h1",
    status: "SCOPE_MISMATCH",
    created_at: "2026-11-26T00:00:00Z",
    summary: "",
    source_url: rule.url,
    source_file_id: null,
  };
  vi.spyOn(apiClient, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/monitors")) return [rule];
    if (path.endsWith("/history")) return [run];
    return [];
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MonitorPanel roomId="room-1" onUseSource={() => {}} onOpenDocument={() => {}} />
    </QueryClientProvider>,
  );
  expect(await screen.findByText("기기 내 요약 필요")).toBeInTheDocument();
  expect(screen.getByText(monitorStatusGuidance("RULES_ONLY_FREE_TEXT")!)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "실행 기록" }));
  expect(await screen.findByText(/계정·읽기 범위 확인 필요/)).toBeInTheDocument();
  expect(screen.getByText(monitorStatusGuidance("SCOPE_MISMATCH")!)).toBeInTheDocument();
  expect(screen.queryByText("SCOPE_MISMATCH")).toBeNull();
  const occurrenceTime = new Date(run.created_at).toLocaleString(undefined, {
    timeZone: displayedZone,
    timeZoneName: "short",
  });
  expect(screen.getByText(occurrenceTime)).toHaveAttribute("datetime", run.created_at);
});

it("saves an explicit checklist value per run, keeps failed edits visible and reloads the server state", async () => {
  const rule = {
    id: "rule",
    name: "주간 마감",
    url: "",
    interval_minutes: 60,
    enabled: true,
    timezone: "Asia/Seoul",
    missed_count: 0,
    last_status: "CHECKLIST_POSTED",
    task: { kind: "checklist", instruction: "주간 마감", items: ["발주 확인"] },
  };
  const first = {
    id: "first",
    status: "CHECKLIST_POSTED",
    summary: "• 발주 확인",
    source_url: "",
    created_at: "2026-11-26T00:00:00Z",
    checklist: [{ label: "발주 확인", checked: false }],
  };
  const second = { ...first, id: "second", created_at: "2026-11-25T00:00:00Z" };
  const rows = [first, second];
  const history = vi
    .spyOn(apiClient, "get")
    .mockImplementation(async (path: string) =>
      path.endsWith("/history") ? structuredClone(rows) : [rule],
    );
  const patch = vi
    .spyOn(apiClient, "patch")
    .mockRejectedValueOnce(new Error("저장 실패"))
    .mockImplementation(async () => {
      first.checklist = [{ label: "발주 확인", checked: true }];
      return null;
    });
  const user = userEvent.setup();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MonitorPanel roomId="room" onUseSource={vi.fn()} onOpenDocument={vi.fn()} />
    </QueryClientProvider>,
  );
  await user.click(await screen.findByRole("button", { name: "실행 기록" }));
  const [newest, older] = await screen.findAllByRole("checkbox", { name: "발주 확인" });
  expect(screen.getAllByText("모델 호출 없음")).toHaveLength(2);
  expect(newest).toBeDefined();
  newest!.focus();
  await user.keyboard("[Space]");
  expect(await screen.findByRole("alert")).toHaveTextContent("저장 실패");
  expect(newest).not.toBeChecked();
  expect(newest).toHaveFocus();
  await user.keyboard("[Space]");
  await waitFor(() => expect(newest).toBeChecked());
  expect(older).not.toBeChecked();
  expect(patch).toHaveBeenCalledTimes(2);
  expect(patch).toHaveBeenNthCalledWith(
    2,
    "/workbench/conversations/room/monitors/rule/runs/first/checklist/0",
    { checked: true },
  );
  expect(history.mock.calls.filter(([path]) => path.endsWith("/history"))).toHaveLength(3);
});
