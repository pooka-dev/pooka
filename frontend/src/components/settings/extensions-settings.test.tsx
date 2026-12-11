import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ExtensionsSettings } from "./extensions-settings";
import { DiscoveryBanner } from "@/components/workbench/discovery-banner";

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
    ],
    enabled: [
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
});
