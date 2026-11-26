import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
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
