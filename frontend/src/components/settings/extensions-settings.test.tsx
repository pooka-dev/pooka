import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as catalogApi from "@/api/extensions-catalog";
import { toast } from "sonner";
import { useSettingsViewStore } from "@/stores/settings-view-store";

vi.mock("sonner", () => ({ toast: Object.assign(vi.fn(), { error: vi.fn(), success: vi.fn() }) }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/chat",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));
import { ExtensionsSettings } from "./extensions-settings";
import { DiscoveryBanner, discoveryTitle } from "@/components/workbench/discovery-banner";
import { workspaceText, type Value } from "@/lib/workspace-text";
import { SettingsOverlay } from "./settings-overlay";

vi.mock("@/api/extensions-catalog", () => ({
  fetchExtensionsCatalog: vi.fn(async () => ({
    default_permission_level: 3,
    discovered: [
      {
        slug: "disc-skill-alpha",
        kind: "skill",
        name: "Alpha Skill",
        description: "Discovered skill",
        source: "discovered",
        enabled: false,
        status: "available",
        toggle_readonly: false,
        can_delete: false,
        trusted: false,
        env_keys: [],
        tool_names: [],
        children: [],
      },
      {
        slug: "disc-plugin-gone",
        kind: "plugin",
        name: "Gone Plugin",
        description: "",
        source: "discovered",
        enabled: false,
        status: "available",
        toggle_readonly: false,
        can_delete: false,
        trusted: false,
        env_keys: [],
        tool_names: [],
        children: [],
        failure_reason: "folder_missing",
      },
    ],
    enabled: [
      {
        slug: "disc-skill-beta",
        kind: "skill",
        name: "Beta Skill",
        description: "Enabled from discovery",
        source: "discovered",
        enabled: true,
        status: "available",
        toggle_readonly: false,
        can_delete: true,
        trusted: false,
        env_keys: [],
        tool_names: [],
        children: [],
      },
      {
        slug: "pooka-browser",
        kind: "connector",
        name: "브라우저",
        description: "Built-in browser",
        source: "bundled",
        enabled: true,
        status: "available",
        toggle_readonly: false,
        can_delete: false,
        trusted: false,
        env_keys: [],
        tool_names: ["read_web_page"],
        children: [],
      },
      {
        slug: "demo-plugin",
        kind: "plugin",
        name: "Demo Plugin",
        description: "User plugin",
        source: "imported",
        enabled: true,
        status: "available",
        toggle_readonly: false,
        can_delete: true,
        trusted: false,
        env_keys: [],
        tool_names: [],
        children: [
          {
            slug: "demo-plugin-conn",
            kind: "connector",
            name: "Notion",
            description: "Notion connector",
            enabled: true,
            status: "trusted",
            trusted: true,
            env_keys: ["API_KEY"],
            tool_names: [],
          },
        ],
      },
    ],
    disabled: [],
    runners: [
      { id: "claude", label: "Claude Code", version: "1.0", status: "needs_update", detail: "" },
      { id: "codex", label: "Codex", version: "0.9", status: "all", detail: "" },
    ],
    enabled_top_level_count: 2,
  })),
  previewSingleBox: vi.fn(),
  addSingleBox: vi.fn(),
  uploadPluginArchive: vi.fn(),
  enableAllDiscovered: vi.fn(async () => ({ added: 1, skipped: 0, items: ["disc-skill-alpha"] })),
  enableDiscoveredExtension: vi.fn(async () => ({ added: 1, skipped: 0, items: ["disc-skill-alpha"] })),
  importPluginFolder: vi.fn(),
  probeExtension: vi.fn(),
  reloginExtension: vi.fn(),
  dismissDiscovered: vi.fn(async () => ({ dismissed: 1 })),
  toggleExtension: vi.fn(async () => ({ slug: "demo-plugin", enabled: false })),
  trustExtension: vi.fn(async () => ({ slug: "demo-plugin-conn", trusted: false })),
  deleteExtension: vi.fn(async () => ({ deleted: true })),
  configureExtensionSecrets: vi.fn(),
}));

describe("Phase 3-4 ExtensionsSettings & DiscoveryBanner", () => {
  it("renders bundled browser, expandable plugin children, runner support, and default permission level", async () => {
    const user = userEvent.setup();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <ExtensionsSettings />
      </QueryClientProvider>,
    );

    await waitFor(() => expect(screen.getByText("브라우저")).toBeInTheDocument());
    expect(screen.getByText("Alpha Skill")).toBeInTheDocument();
    expect(screen.getByText("업데이트 필요 · 1.0")).toBeInTheDocument();
    expect(screen.getByText("모두 사용")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "구성 요소 보기" }));
    expect(screen.getByText("Notion")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "신뢰 해제" })).toBeInTheDocument();
  });

  it("renders DiscoveryBanner with 10s countdown and dismisses on 나중에", async () => {
    const user = userEvent.setup();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <DiscoveryBanner eligible={true} paused={true} />
      </QueryClientProvider>,
    );

    await waitFor(() =>
      expect(screen.getByText("내 CLI에서 스킬 1개를 찾았습니다")).toBeInTheDocument(),
    );
    expect(screen.getByText("10초 후 모두 연동합니다")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "나중에" }));
  });

  it("counts only enable-able items, pauses only while paused, and resumes from the remaining seconds", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    try {
      vi.mocked(catalogApi.enableAllDiscovered).mockResolvedValueOnce({
        added: 0,
        skipped: 0,
        items: [],
        failed: 1,
        failures: [{ slug: "disc-skill-alpha", name: "Alpha Skill", reason: "unreadable" }],
      });
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      const view = (paused: boolean) => (
        <QueryClientProvider client={qc}>
          <DiscoveryBanner eligible={true} paused={paused} />
        </QueryClientProvider>
      );
      const { rerender } = render(view(false));
      await waitFor(() =>
        expect(screen.getByText("내 CLI에서 스킬 1개를 찾았습니다")).toBeInTheDocument(),
      );
      act(() => vi.advanceTimersByTime(3000));
      expect(screen.getByText("7초 후 모두 연동합니다")).toBeInTheDocument();

      rerender(view(true));
      act(() => vi.advanceTimersByTime(3000));
      expect(screen.getByText("7초 후 모두 연동합니다")).toBeInTheDocument();

      rerender(view(false));
      act(() => vi.advanceTimersByTime(1000));
      expect(screen.getByText("6초 후 모두 연동합니다")).toBeInTheDocument();

      act(() => vi.advanceTimersByTime(6000));
      await waitFor(() => expect(screen.getAllByText("0개 연동 · 1개 실패")).toHaveLength(2));
      fireEvent.click(screen.getByRole("button", { name: "자세히" }));
      expect(useSettingsViewStore.getState().section).toBe("extensions");
      expect(useSettingsViewStore.getState().focusTarget).toBe("discovered");
      expect(screen.queryByText("0개 연동 · 1개 실패")).not.toBeInTheDocument();
    } finally {
      vi.useRealTimers();
      useSettingsViewStore.getState().close();
    }
  });

  it("shows one 추가 button after 확인, keeps the text on cancel, and marks failed discoveries", async () => {
    const user = userEvent.setup();
    vi.mocked(catalogApi.previewSingleBox).mockResolvedValueOnce({
      input_kind: "command",
      connectors: [
        {
          slug: "fake-mcp",
          kind: "connector",
          name: "fake_mcp.py",
          transport: "stdio",
          remote_host: null,
          command_preview: "python3 /very/long/path/that/should/wrap/inside/the/card/fake_mcp.py",
          env_keys: [],
          auth_state: "ready",
          tools: [],
        },
      ],
      skills: [],
      skipped_hooks: 0,
      skipped_executables: 0,
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <ExtensionsSettings />
      </QueryClientProvider>,
    );
    await waitFor(() => expect(screen.getByText("Gone Plugin")).toBeInTheDocument());
    expect(screen.getByText("폴더 없음")).toBeInTheDocument();

    const box = screen.getByRole("textbox", { name: /주소, 명령, 설정/ });
    await user.type(box, "python3 fake_mcp.py");
    await user.click(screen.getByRole("button", { name: "확인" }));
    await waitFor(() => expect(screen.getByText(/fake_mcp\.py · 기기 안 연결/)).toBeInTheDocument());
    expect(screen.getAllByRole("button", { name: "추가" })).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "확인" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "취소" }));
    expect(screen.getByRole("button", { name: "확인" })).toBeInTheDocument();
    expect(box).toHaveValue("python3 fake_mcp.py");
  });

  it("shows the added row right after adding, once", async () => {
    const user = userEvent.setup();
    const fetchCatalog = vi.mocked(catalogApi.fetchExtensionsCatalog);
    const original = fetchCatalog.getMockImplementation()!;
    const base = await original();
    let added = false;
    fetchCatalog.mockImplementation(async () =>
      added
        ? {
            ...base,
            enabled: [
              {
                ...base.enabled[0]!,
                slug: "weekly",
                name: "weekly-report",
                description: "",
                source: "manual",
              },
              ...base.enabled,
            ],
          }
        : base,
    );
    vi.mocked(catalogApi.previewSingleBox).mockResolvedValueOnce({
      input_kind: "skill_md",
      connectors: [],
      skills: [
        {
          slug: "weekly",
          kind: "skill",
          name: "weekly-report",
          description: "주간 업무를 세 줄로 요약한다.",
          env_keys: [],
          auth_state: "ready",
          tools: [],
        },
      ],
      skipped_hooks: 0,
      skipped_executables: 0,
    });
    vi.mocked(catalogApi.addSingleBox).mockImplementationOnce(async () => {
      added = true;
      return { added: 1, skipped: 0, items: ["weekly"] };
    });
    try {
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      render(
        <QueryClientProvider client={qc}>
          <ExtensionsSettings />
        </QueryClientProvider>,
      );
      await waitFor(() => expect(screen.getByText("브라우저")).toBeInTheDocument());
      const box = screen.getByRole("textbox", { name: /주소, 명령, 설정/ });
      await user.type(box, "---");
      await user.click(screen.getByRole("button", { name: "확인" }));
      expect(await screen.findByText("주간 업무를 세 줄로 요약한다.")).toBeInTheDocument();
      await user.click(screen.getByRole("button", { name: "추가" }));
      const enabled = screen.getByRole("region", { name: "연동됨" });
      await waitFor(() => expect(within(enabled).getAllByText("weekly-report")).toHaveLength(1));
      await waitFor(() => expect(fetchCatalog.mock.calls.length).toBeGreaterThan(1));
      expect(within(enabled).getAllByText("weekly-report")).toHaveLength(1);
    } finally {
      fetchCatalog.mockImplementation(original);
    }
  });

  it("clears a shown preview when the text changes", async () => {
    const user = userEvent.setup();
    vi.mocked(catalogApi.previewSingleBox).mockResolvedValueOnce({
      input_kind: "command",
      connectors: [],
      skills: [{ slug: "x", kind: "skill", name: "x-skill", env_keys: [], auth_state: "ready", tools: [] }],
      skipped_hooks: 0,
      skipped_executables: 0,
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <ExtensionsSettings />
      </QueryClientProvider>,
    );
    const box = await screen.findByRole("textbox", { name: /주소, 명령, 설정/ });
    await user.type(box, "first");
    await user.click(screen.getByRole("button", { name: "확인" }));
    expect(await screen.findByText(/x-skill/)).toBeInTheDocument();
    await user.type(box, " changed");
    expect(screen.queryByText(/x-skill/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "확인" })).toBeInTheDocument();
  });

  it("decides row actions by list, and reports an enable failure", async () => {
    const user = userEvent.setup();
    vi.mocked(catalogApi.enableDiscoveredExtension).mockRejectedValueOnce(new Error("Not Found"));
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <ExtensionsSettings />
      </QueryClientProvider>,
    );
    const betaRow = (await screen.findByText("Beta Skill")).closest("li")!;
    expect(within(betaRow).getByRole("button", { name: "연동 해제" })).toBeInTheDocument();
    expect(within(betaRow).getByRole("button", { name: "Beta Skill 메뉴" })).toBeInTheDocument();

    const alphaRow = screen.getByText("Alpha Skill").closest("li")!;
    await user.click(within(alphaRow).getByRole("button", { name: "연동" }));
    await waitFor(() => expect(toast.error).toHaveBeenCalled());
  });

  it("disables 모두 연동 when no discovered item can be enabled", async () => {
    const fetchCatalog = vi.mocked(catalogApi.fetchExtensionsCatalog);
    const base = await fetchCatalog.getMockImplementation()!();
    fetchCatalog.mockResolvedValueOnce({
      ...base,
      discovered: base.discovered.filter((item) => item.failure_reason),
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <ExtensionsSettings />
      </QueryClientProvider>,
    );
    expect(await screen.findByText("Gone Plugin")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "모두 연동" })).toBeDisabled();
  });

  it("shows plugin preview skills with their descriptions", async () => {
    const user = userEvent.setup();
    vi.mocked(catalogApi.uploadPluginArchive).mockResolvedValueOnce({
      slug: "kit",
      name: "e2e-meeting-kit",
      description: "회의록 플러그인",
      format: "claude",
      skills: [{ slug: "kit-notes", name: "meeting-notes", description: "회의 내용을 회의록으로 정리한다." }],
      connectors: [],
      skipped_hooks: 1,
      skipped_executables: 1,
      committed: false,
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { container } = render(
      <QueryClientProvider client={qc}>
        <ExtensionsSettings />
      </QueryClientProvider>,
    );
    await screen.findByText("브라우저");
    const input = container.querySelector<HTMLInputElement>('input[type="file"]')!;
    await user.upload(input, new File(["zip"], "kit.zip", { type: "application/zip" }));
    expect(await screen.findByText("회의 내용을 회의록으로 정리한다.")).toBeInTheDocument();
    expect(screen.getByText("회의록 플러그인")).toBeInTheDocument();
  });

  it("brings 발견됨 into focus when opened from the banner's 자세히", async () => {
    useSettingsViewStore.getState().open("extensions", null, "discovered");
    try {
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      render(
        <QueryClientProvider client={qc}>
          <ExtensionsSettings />
        </QueryClientProvider>,
      );
      await waitFor(() => expect(screen.getByRole("heading", { name: /^발견됨/ })).toHaveFocus());
      expect(useSettingsViewStore.getState().focusTarget).toBeNull();
    } finally {
      useSettingsViewStore.getState().close();
    }
  });

  describe("description collapse", () => {
    const heights = { scroll: 0, client: 0 };
    const scrollHeight = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollHeight");
    const clientHeight = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientHeight");
    afterEach(() => {
      if (scrollHeight) Object.defineProperty(HTMLElement.prototype, "scrollHeight", scrollHeight);
      if (clientHeight) Object.defineProperty(HTMLElement.prototype, "clientHeight", clientHeight);
    });

    it("collapses long descriptions to two lines with a per-item 더 보기 / 접기 toggle", async () => {
      heights.scroll = 120;
      heights.client = 40;
      Object.defineProperty(HTMLElement.prototype, "scrollHeight", { configurable: true, get: () => heights.scroll });
      Object.defineProperty(HTMLElement.prototype, "clientHeight", { configurable: true, get: () => heights.client });
      const user = userEvent.setup();
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      render(
        <QueryClientProvider client={qc}>
          <ExtensionsSettings />
        </QueryClientProvider>,
      );
      await waitFor(() => expect(screen.getByText("Discovered skill")).toBeInTheDocument());
      const description = screen.getByText("Discovered skill");
      expect(description.className).toContain("line-clamp-2");
      const row = description.closest("li")!;
      const toggle = within(row).getByRole("button", { name: "더 보기" });
      expect(toggle).toHaveAttribute("aria-expanded", "false");
      await user.click(toggle);
      expect(within(row).getByRole("button", { name: "접기" })).toHaveAttribute("aria-expanded", "true");
      expect(description.className).not.toContain("line-clamp-2");
      expect(screen.getAllByRole("button", { name: "더 보기" }).length).toBeGreaterThan(0);
    });
  });

  it("ignores a 확인 answer for text that changed, commits exactly the previewed text, and moves focus", async () => {
    const user = userEvent.setup();
    let release: (value: Awaited<ReturnType<typeof catalogApi.previewSingleBox>>) => void = () => {};
    const answer = (name: string) => ({
      input_kind: "command",
      connectors: [],
      skills: [{ slug: name, kind: "skill", name, env_keys: [], auth_state: "ready", tools: [] }],
      skipped_hooks: 0,
      skipped_executables: 0,
    });
    vi.mocked(catalogApi.previewSingleBox)
      .mockImplementationOnce(() => new Promise((resolve) => (release = resolve)))
      .mockResolvedValueOnce(answer("second-skill"))
      .mockResolvedValueOnce(answer("second-skill"));
    vi.mocked(catalogApi.addSingleBox).mockResolvedValueOnce({ added: 1, skipped: 0, items: ["second-skill"] });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <ExtensionsSettings />
      </QueryClientProvider>,
    );
    const box = await screen.findByRole("textbox", { name: /주소, 명령, 설정/ });
    await user.type(box, "first");
    await user.click(screen.getByRole("button", { name: "확인" }));
    await user.type(box, " more");
    await act(async () => release(answer("first-skill")));
    expect(screen.queryByText(/first-skill/)).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "확인" }));
    const add = await screen.findByRole("button", { name: "추가" });
    expect(screen.getByText(/second-skill/)).toBeInTheDocument();
    await waitFor(() => expect(add).toHaveFocus());
    await user.click(screen.getByRole("button", { name: "취소" }));
    expect(box).toHaveFocus();

    await user.click(screen.getByRole("button", { name: "확인" }));
    await user.click(await screen.findByRole("button", { name: "추가" }));
    expect(catalogApi.addSingleBox).toHaveBeenLastCalledWith("first more");
  });

  it("pauses while the card has the mouse or focus, each on its own", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    try {
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      render(
        <QueryClientProvider client={qc}>
          <DiscoveryBanner eligible={true} paused={false} />
        </QueryClientProvider>,
      );
      const card = await screen.findByRole("region", { name: "내 CLI에서 스킬 1개를 찾았습니다" });
      fireEvent.pointerEnter(card);
      act(() => screen.getByRole("button", { name: "나중에" }).focus());
      fireEvent.pointerLeave(card);
      act(() => vi.advanceTimersByTime(3000));
      expect(screen.getByText("10초 후 모두 연동합니다")).toBeInTheDocument();
      act(() => screen.getByRole("button", { name: "나중에" }).blur());
      act(() => vi.advanceTimersByTime(2000));
      expect(screen.getByText("8초 후 모두 연동합니다")).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("reports a failed automatic enable and goes back to the card instead of staying at 0초", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    try {
      vi.mocked(catalogApi.enableAllDiscovered).mockRejectedValueOnce(new Error("연결 실패"));
      const enableCalls = vi.mocked(catalogApi.enableAllDiscovered).mock.calls.length;
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      render(
        <QueryClientProvider client={qc}>
          <DiscoveryBanner eligible={true} paused={false} />
        </QueryClientProvider>,
      );
      await screen.findByText("10초 후 모두 연동합니다");
      act(() => vi.advanceTimersByTime(10_000));
      await waitFor(() => expect(toast.error).toHaveBeenCalledWith("연결 실패"));
      expect(screen.queryByText(/0초 후 모두 연동합니다/)).not.toBeInTheDocument();
      expect(screen.getByRole("button", { name: "지금 연동" })).toBeEnabled();
      act(() => vi.advanceTimersByTime(15_000));
      expect(vi.mocked(catalogApi.enableAllDiscovered).mock.calls.length).toBe(enableCalls + 1);
    } finally {
      vi.useRealTimers();
    }
  });

  it("names each kind in the banner title, with English singular and plural", () => {
    const item = (kind: string) => ({ kind }) as catalogApi.ExtensionItem;
    const ko = Object.assign((key: string, values?: readonly Value[]) => workspaceText("ko", key, values), {
      locale: "ko" as const,
    });
    const en = Object.assign((key: string, values?: readonly Value[]) => workspaceText("en", key, values), {
      locale: "en" as const,
    });
    expect(discoveryTitle(ko, [item("skill"), item("skill"), item("plugin")])).toBe(
      "내 CLI에서 확장 3개를 찾았습니다 (스킬 2개 · 플러그인 1개)",
    );
    expect(discoveryTitle(en, [item("skill"), item("skill"), item("plugin")])).toBe(
      "Found 3 extensions in your CLI tools (2 skills · 1 plugin)",
    );
    expect(discoveryTitle(ko, [item("skill"), item("connector"), item("connector")])).toBe(
      "내 CLI에서 스킬 1개와 연결 2개를 찾았습니다",
    );
    expect(discoveryTitle(en, [item("skill"), item("connector"), item("connector")])).toBe(
      "Found 1 skill and 2 connectors in your CLI tools",
    );
    expect(discoveryTitle(en, [item("skill")])).toBe("Found 1 skill in your CLI tools");
    expect(discoveryTitle(en, [item("connector"), item("connector")])).toBe("Found 2 connectors in your CLI tools");
    expect(discoveryTitle(en, [item("plugin")])).toBe("Found 1 plugin in your CLI tools");
  });

  it("lands on 발견됨 through the settings overlay without the title taking focus back", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    qc.setQueryData(["workbench", undefined, "extensions"], await catalogApi.fetchExtensionsCatalog());
    render(
      <div data-app-frame>
        <div data-testid="workspace">
          <button type="button">invoker</button>
        </div>
        <QueryClientProvider client={qc}>
          <SettingsOverlay />
        </QueryClientProvider>
      </div>,
    );
    try {
      act(() => useSettingsViewStore.getState().open("extensions", null, "discovered"));
      const heading = await screen.findByRole("heading", { name: /^발견됨/ });
      await waitFor(() => expect(heading).toHaveFocus());
      await act(async () => new Promise((resolve) => setTimeout(resolve, 60)));
      expect(document.activeElement).toBe(heading);
    } finally {
      act(() => {
        useSettingsViewStore.getState().close();
      });
    }
  });

  it("commits once on a double click, keeps text typed meanwhile, and returns focus to the box", async () => {
    const user = userEvent.setup();
    let finish: (value: { added: number; skipped: number; items: string[] }) => void = () => {};
    vi.mocked(catalogApi.previewSingleBox).mockResolvedValueOnce({
      input_kind: "command",
      connectors: [],
      skills: [{ slug: "once", kind: "skill", name: "once-skill", env_keys: [], auth_state: "ready", tools: [] }],
      skipped_hooks: 0,
      skipped_executables: 0,
    });
    vi.mocked(catalogApi.addSingleBox).mockImplementationOnce(() => new Promise((resolve) => (finish = resolve)));
    const before = vi.mocked(catalogApi.addSingleBox).mock.calls.length;
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <ExtensionsSettings />
      </QueryClientProvider>,
    );
    const box = await screen.findByRole("textbox", { name: /주소, 명령, 설정/ });
    await user.type(box, "once");
    await user.click(screen.getByRole("button", { name: "확인" }));
    const add = await screen.findByRole("button", { name: "추가" });
    fireEvent.click(add);
    fireEvent.click(add);
    expect(vi.mocked(catalogApi.addSingleBox).mock.calls.length).toBe(before + 1);
    expect(add).toBeDisabled();
    fireEvent.change(box, { target: { value: "next idea" } });
    await act(async () => finish({ added: 1, skipped: 0, items: ["once"] }));
    expect(box).toHaveValue("next idea");
    await waitFor(() => expect(box).toHaveFocus());
  });

  it("never shows a late text answer next to a plugin preview", async () => {
    const user = userEvent.setup();
    let release: (value: Awaited<ReturnType<typeof catalogApi.previewSingleBox>>) => void = () => {};
    vi.mocked(catalogApi.previewSingleBox).mockImplementationOnce(
      () => new Promise((resolve) => (release = resolve)),
    );
    vi.mocked(catalogApi.uploadPluginArchive).mockResolvedValueOnce({
      slug: "kit",
      name: "late-kit",
      description: "",
      format: "claude",
      skills: [{ slug: "kit-a", name: "kit-a" }],
      connectors: [],
      skipped_hooks: 0,
      skipped_executables: 0,
      committed: false,
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { container } = render(
      <QueryClientProvider client={qc}>
        <ExtensionsSettings />
      </QueryClientProvider>,
    );
    const box = await screen.findByRole("textbox", { name: /주소, 명령, 설정/ });
    await user.type(box, "text");
    await user.click(screen.getByRole("button", { name: "확인" }));
    await user.upload(
      container.querySelector<HTMLInputElement>('input[type="file"]')!,
      new File(["zip"], "kit.zip", { type: "application/zip" }),
    );
    expect(await screen.findByText(/late-kit/)).toBeInTheDocument();
    await act(async () =>
      release({
        input_kind: "command",
        connectors: [],
        skills: [{ slug: "t", kind: "skill", name: "text-skill", env_keys: [], auth_state: "ready", tools: [] }],
        skipped_hooks: 0,
        skipped_executables: 0,
      }),
    );
    expect(screen.queryByText(/text-skill/)).not.toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /^(추가|연동)$/ }).filter((b) => b.closest("section[aria-label='추가']"))).toHaveLength(1);
  });

  it("moves focus to 자세히 and announces the result after a 모두 연동 with failures", async () => {
    const user = userEvent.setup();
    vi.mocked(catalogApi.enableAllDiscovered).mockResolvedValueOnce({
      added: 0,
      skipped: 0,
      items: [],
      failed: 1,
      failures: [{ slug: "disc-skill-alpha", name: "Alpha Skill", reason: "unreadable" }],
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <ExtensionsSettings />
      </QueryClientProvider>,
    );
    const live = screen.getAllByRole("status").find((node) => node.className.includes("sr-only"))!;
    expect(live).toHaveTextContent("");
    await user.click(await screen.findByRole("button", { name: "모두 연동" }));
    await waitFor(() => expect(live).toHaveTextContent("0개 연동 · 1개 실패"));
    expect(screen.getByRole("button", { name: "자세히" })).toHaveFocus();
  });

  it("focuses the banner result's 자세히 only when the user started the enable", async () => {
    const user = userEvent.setup();
    vi.mocked(catalogApi.enableAllDiscovered).mockResolvedValueOnce({
      added: 0,
      skipped: 0,
      items: [],
      failed: 1,
      failures: [{ slug: "disc-skill-alpha", name: "Alpha Skill", reason: "unreadable" }],
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { container } = render(
      <QueryClientProvider client={qc}>
        <DiscoveryBanner eligible={true} paused={true} />
      </QueryClientProvider>,
    );
    const live = container.querySelector<HTMLElement>("p[role='status']")!;
    await user.click(await screen.findByRole("button", { name: "지금 연동" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "자세히" })).toHaveFocus());
    expect(container.querySelector("p[role='status']")).toBe(live);
    expect(live).toHaveTextContent("0개 연동 · 1개 실패");
  });
});
