import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { apiClient } from "@/lib/api-client";
import { MonitorPanel } from "./monitor-panel";
import { monitorStatusGuidance, monitorStatusLabel } from "./monitor-status";
import { VisitScreenshot } from "./visit-screenshot";

afterEach(() => vi.restoreAllMocks());

// Run statuses that end without any outbound summary and keep the previous baseline.
const blocked = [
  "SCOPE_MISMATCH",
  "EXTERNAL_CONSENT_REQUIRED",
  "RULES_ONLY_FREE_TEXT",
  "SUMMARY_LEASE_SHORT",
  "SUMMARY_REVOKED",
  "RUNNER_UNAVAILABLE",
  "PROMPT_REVOKED",
  "PROMPT_LEASE_SHORT",
  "PROMPT_FAILED",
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
  const occurrenceTime = new Date(run.created_at).toLocaleString("ko", {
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

it("reopens the requested notice occurrence, registers its cited file and rechecks the saved version", async () => {
  const scope = {origin:"합성 포털",vendor:"합성 거래처",workbook_id:"book",targets:[{item:"T-17",sheet:"Sheet1",cell:"B4"}],source_ids:[]};
  const rule = {id:"rule",name:"단가 반영",url:"",interval_minutes:1440,enabled:true,timezone:"Asia/Seoul",missed_count:0,task:{kind:"modify",notice_scope:scope}};
  const run = {id:"held",status:"NOTICE_CONFIRMATION_REQUIRED",summary:"",created_at:"2031-01-30T15:30:00Z",
    notice_review:{version:"original-version",reason:"REGISTRATION_REQUIRED",selected:{},business_date:"2031-01-31",
      candidates:[{id:"source",filename:"단가.txt",revision:"R2",reason:"REGISTRATION_REQUIRED",prices:{}}]}};
  const root="/workbench/conversations/room/monitors";
  const get=vi.spyOn(apiClient,"get").mockImplementation(async path=>{
    if(path===root)return [rule];
    if(path===root+"/runs/held")return run;
    return [];
  });
  const post=vi.spyOn(apiClient,"post").mockResolvedValue({});
  const patch=vi.spyOn(apiClient,"patch").mockResolvedValue({});
  render(<QueryClientProvider client={new QueryClient()}>
    <MonitorPanel roomId="room" target={{kind:"notice",room_id:"room",room_title:null,run_id:"held",rule_id:"rule",title:"단가 반영",occurred_at:run.created_at}} onOpenDocument={vi.fn()} onUseSource={vi.fn()}/>
  </QueryClientProvider>);
  expect(await screen.findByText("업무 기준일 · 2031-01-31")).toBeVisible();
  expect(screen.getByRole("link",{name:"단가.txt"})).toHaveAttribute("href","/api/files/source?disposition=attachment");
  fireEvent.click(screen.getByRole("button",{name:"공지 등록"}));
  expect(patch).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button",{name:"공지 등록 변경 확정"}));
  await waitFor(()=>expect(patch).toHaveBeenCalledWith(root+"/rule/notices",{confirmed:true,register_ids:["source"],remove_ids:[]}));
  fireEvent.click(screen.getByRole("button",{name:"이 회차 다시 준비"}));
  await waitFor(()=>expect(post).toHaveBeenCalledWith(root+"/rule/runs/held/notice-review",{version:"original-version",choices:{}}));
  expect(get.mock.calls.map(([path])=>path)).not.toContain(root+"/rule/history");
});

it("grants daily external consent for a blocked prompt schedule using prompt_engine", async () => {
  const root = "/workbench/conversations/room/monitors";
  const rule = {
    id: "prompt-rule",
    name: "주간 AI 보고",
    url: "",
    selector: "main",
    interval_minutes: 1440,
    timezone: "Asia/Seoul",
    enabled: true,
    next_due: null,
    missed_count: 0,
    last_status: "EXTERNAL_CONSENT_REQUIRED",
    active_id: null,
    summary_engine: "diff",
    prompt_engine: "claude",
    prompt_model: "claude-sonnet-4-5",
    allow_external: true,
    task: { kind: "prompt", instruction: "이번 주 핵심 이슈를 요약해줘" },
  };
  vi.spyOn(apiClient, "get").mockImplementation(async (path: string) => {
    if (path === root) return [rule];
    if (path === root + "/external-destinations") {
      return { claude: "Claude Code (Anthropic)", codex: "Codex (OpenAI)" };
    }
    return [];
  });
  const post = vi.spyOn(apiClient, "post").mockResolvedValue({});
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MonitorPanel
        roomId="room"
        target={{
          kind: "consent",
          room_id: "room",
          room_title: null,
          run_id: "blocked-run",
          rule_id: "prompt-rule",
          title: "주간 AI 보고",
          occurred_at: "2026-12-09T00:00:00Z",
        }}
        onOpenDocument={vi.fn()}
        onUseSource={vi.fn()}
      />
    </QueryClientProvider>,
  );
  const allowButton = await screen.findByRole("button", { name: "오늘 외부 전송 허용" });
  await waitFor(() => expect(allowButton).toBeEnabled());
  fireEvent.click(allowButton);
  await waitFor(() =>
    expect(post).toHaveBeenCalledWith(root + "/prompt-rule/runs/blocked-run/consent", {
      destination: "Claude Code (Anthropic)",
      engine: "claude",
      timezone: "Asia/Seoul",
    }),
  );
});

it("requires consent, syncs effort on model change, and lets users remove deleted sources when editing a prompt rule", async () => {
  const root = "/workbench/conversations/room/monitors";
  const rule = {
    id: "prompt-edit",
    name: "주간 분석",
    url: "",
    selector: "main",
    interval_minutes: 1440,
    at_time: "09:00",
    weekday: 0,
    timezone: "Asia/Seoul",
    enabled: true,
    next_due: "2027-01-04T00:00:00Z",
    missed_count: 0,
    last_status: "TASK_SOURCE_UNAVAILABLE",
    active_id: null,
    summary_engine: "diff",
    prompt_engine: "claude",
    prompt_model: "claude-opus-4-6",
    prompt_effort: "max",
    allow_external: true,
    task: {
      kind: "prompt",
      instruction: "주간 분석을 작성해줘",
      source_file_ids: ["deadbeef-1111-2222-3333-444444444444"],
      monitor_rule_ids: [],
    },
  };
  vi.spyOn(apiClient, "get").mockImplementation(async (path: string) =>
    path === root ? [rule] : [],
  );
  vi.spyOn(apiClient, "post").mockResolvedValue({
    suggested_prompt: "",
    prompt_from_previous_turn: false,
    previous_turn_available: false,
    sources: [],
    runners: [
      {
        engine: "claude",
        label: "Claude Code",
        location: "external",
        available: true,
        detail: "사용자 CLI 계정",
        destination: "Claude Code (Anthropic)",
        model: "claude-opus-4-6",
        default_effort: "high",
        models: [
          {
            id: "claude-opus-4-6",
            label: "Claude Opus 4.6",
            efforts: ["low", "medium", "high", "max"],
            default_effort: "high",
          },
          {
            id: "claude-haiku-4-5",
            label: "Claude Haiku 4.5",
            efforts: ["low", "medium"],
            default_effort: "low",
          },
        ],
      },
    ],
  });
  const patch = vi.spyOn(apiClient, "patch").mockResolvedValue({});

  expect(monitorStatusGuidance("RULES_ONLY_FREE_TEXT", "prompt")).toContain("로컬 모델");

  render(
    <QueryClientProvider client={new QueryClient()}>
      <MonitorPanel roomId="room" onOpenDocument={vi.fn()} onUseSource={vi.fn()} />
    </QueryClientProvider>,
  );

  fireEvent.click(await screen.findByRole("button", { name: "수정" }));
  const deletedBox = await screen.findByRole("checkbox", { name: /삭제된 자료 \(deadbeef\)/ });
  expect(deletedBox).toBeChecked();
  fireEvent.click(deletedBox);
  expect(deletedBox).not.toBeChecked();

  // Switching to Haiku must reconcile incompatible effort ("max") to Haiku's default ("low").
  fireEvent.change(screen.getByLabelText("모델"), { target: { value: "claude-haiku-4-5" } });
  expect(screen.getByLabelText("노력 수준")).toHaveValue("low");

  // Submitting without ticking external consent must not call PATCH.
  fireEvent.submit(screen.getByRole("button", { name: "변경 저장" }).closest("form")!);
  expect(patch).not.toHaveBeenCalled();

  fireEvent.click(screen.getByRole("checkbox", { name: /Claude Code \(Anthropic\)으로 전송하는 데 동의/ }));
  fireEvent.click(screen.getByRole("button", { name: "변경 저장" }));

  await waitFor(() =>
    expect(patch).toHaveBeenCalledWith(
      root + "/prompt-edit",
      expect.objectContaining({
        prompt_engine: "claude",
        prompt_model: "claude-haiku-4-5",
        prompt_effort: "low",
        allow_external: true,
        external_consent_destination: "Claude Code (Anthropic)",
        task: expect.objectContaining({
          kind: "prompt",
          source_file_ids: [],
        }),
      }),
    ),
  );
});

it("does not flash deleted sources while context loads, preserves unlisted models, and keeps time input mounted when cleared", async () => {
  const root = "/workbench/conversations/room/monitors";
  const rule = {
    id: "prompt-preserve",
    name: "보존 검증",
    url: "",
    selector: "main",
    interval_minutes: 1440,
    at_time: "09:00",
    weekday: 0,
    timezone: "Asia/Seoul",
    enabled: true,
    next_due: "2027-01-04T00:00:00Z",
    missed_count: 0,
    last_status: "READY",
    active_id: null,
    summary_engine: "diff",
    prompt_engine: "claude",
    prompt_model: "claude-legacy-custom",
    prompt_effort: "high",
    allow_external: true,
    task: {
      kind: "prompt",
      instruction: "주간 점검",
      source_file_ids: ["file-valid-1111"],
      monitor_rule_ids: [],
    },
  };
  let resolveContext!: (value: unknown) => void;
  const pendingContext = new Promise((resolve) => {
    resolveContext = resolve;
  });
  vi.spyOn(apiClient, "get").mockImplementation(async (path: string) =>
    path === root ? [rule] : [],
  );
  vi.spyOn(apiClient, "post").mockReturnValue(pendingContext as Promise<never>);

  render(
    <QueryClientProvider client={new QueryClient()}>
      <MonitorPanel roomId="room" onOpenDocument={vi.fn()} onUseSource={vi.fn()} />
    </QueryClientProvider>,
  );

  fireEvent.click(await screen.findByRole("button", { name: "수정" }));
  expect(await screen.findByText("실행기와 방 자료를 확인하는 중…")).toBeVisible();
  expect(screen.queryByText(/삭제된 자료/)).toBeNull();

  resolveContext({
    suggested_prompt: "",
    prompt_from_previous_turn: false,
    previous_turn_available: false,
    sources: [
      { id: "file-valid-1111", kind: "file", label: "notes.txt", detail: "이 방의 파일", preselected: false },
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

  await waitFor(() => expect(screen.queryByText("실행기와 방 자료를 확인하는 중…")).toBeNull());
  expect(screen.queryByText(/삭제된 자료/)).toBeNull();
  expect(screen.getByLabelText("모델")).toHaveValue("claude-legacy-custom");

  // Clearing the time input must keep it mounted and keep schedule mode on weekly (R2-M12).
  const timeInput = screen.getByLabelText("실행 시각");
  fireEvent.change(timeInput, { target: { value: "" } });
  expect(screen.getByLabelText("실행 시각")).toBeVisible();
  expect(screen.getByLabelText("실행 방식")).toHaveValue("weekly");
});

it("busts image cache on screenshot retry and renders zoom controls cleanly", async () => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  try {
    const refresh = vi.fn().mockResolvedValue(undefined);
    render(
      <QueryClientProvider client={new QueryClient()}>
        <VisitScreenshot
          monitorsPath="conversations/room/monitors"
          runId="run-1"
          screenshotFileId="file-1"
          expiresAt="2099-01-01T00:00:00Z"
          status="SAVED"
          refresh={refresh}
        />
      </QueryClientProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: /방문 화면 보기/ }));
    const img = screen.getByAltText("가림 처리된 방문 화면");
    expect(img).toHaveAttribute(
      "src",
      "/api/workbench/conversations/room/monitors/runs/run-1/screenshot",
    );
    fireEvent.error(img);
    fireEvent.click(screen.getByRole("button", { name: "새로고침" }));
    expect(refresh).toHaveBeenCalledTimes(1);
    expect(screen.getByAltText("가림 처리된 방문 화면")).toHaveAttribute(
      "src",
      "/api/workbench/conversations/room/monitors/runs/run-1/screenshot?r=1",
    );
  } finally {
    vi.unstubAllGlobals();
  }
});
