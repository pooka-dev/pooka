import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { StrictMode, useEffect } from "react";
import { describe, expect, it, vi } from "vitest";
import { dismissDiscovered, type ExtensionItem } from "@/api/extensions-catalog";
import { MarkdownContent } from "@/components/chat/markdown-content.impl";
import { WorkspaceFiles } from "@/components/chat/workspace-files";
import { workspaceFileUrl, workspacePreviewUrl } from "@/lib/a2ui-protocol";
import { SETTINGS_SECTIONS } from "@/lib/settings-sections";
import { CliToolRequest } from "./cli-tool-request";
import { backendWorkspaceQuery, safeWorkspaceDir, workspaceFileQuery } from "@/lib/workspace-query";
import { toast } from "sonner";
import { useDiscoveryDismissal } from "./use-discovery-dismissal";
import { WorkspaceNotice } from "./workspace-notice";

vi.mock("@/api/extensions-catalog", () => ({
  dismissDiscovered: vi.fn(async () => ({})),
}));

const settingsState = vi.hoisted(() => ({
  data: { workspace_notice: { cleaned: 2, failed: 1 } } as { workspace_notice: { cleaned: number; failed: number } | null },
  mutate: vi.fn(),
}));

vi.mock("sonner", () => ({ toast: Object.assign(vi.fn(), { error: vi.fn(), success: vi.fn() }) }));

vi.mock("@/domain/runtime/use-extension-settings", () => ({
  useExtensionSettings: () => ({ data: settingsState.data }),
  useUpdateExtensionSettings: () => ({ mutate: settingsState.mutate }),
}));

vi.mock("@/api/workspaces", () => ({
  fetchChatWorkspace: vi.fn(async () => ({
    room_id: "room-1",
    path: "/ws/261211-3f9a",
    name: "261211-3f9a",
    is_custom: false,
    is_shared: false,
    shared_chat_count: 1,
    fell_back_to_default: false,
    cloud_sync_warning: false,
    files: [
      { name: "v1.md", dir: "artifacts/abc", size: 10, modified_at: "2026-12-11T00:00:00Z" },
      { name: "notes.txt", dir: "", size: 5, modified_at: "2026-12-11T00:00:00Z" },
    ],
    downloads: [],
    backups: [],
  })),
  restoreWorkspaceBackup: vi.fn(),
}));

vi.mock("@/components/workbench/shared", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/components/workbench/shared")>()),
  useWorkbenchData: () => ({ data: { items: [] }, isPending: false, isError: false, isSuccess: true }),
}));

const entries = [{ token: "[P1#a7c2]", original: "김민지", kind: "PER" }];

describe("answer markdown with pseudonym preview", () => {
  it("renders the answer once and marks real values outside code", () => {
    const { container } = render(
      <MarkdownContent
        content={"담당자 **김민지**에게 연락하세요.\n\n`김민지`"}
        pseudonyms={{ entries, enabled: true }}
      />,
    );
    expect(screen.getAllByText(/담당자/)).toHaveLength(1);
    const marked = screen.getAllByRole("button", { name: /AI에게는 \[P1#a7c2\]로 보냈습니다/ });
    expect(marked).toHaveLength(1);
    expect(marked[0]).toHaveTextContent("김민지");
    expect(container.querySelector("code")).toHaveTextContent("김민지");
  });

  it("shows no marks when the preview is off", () => {
    const { container } = render(
      <MarkdownContent content="담당자 김민지" pseudonyms={{ entries, enabled: false }} />,
    );
    expect(screen.queryByRole("button", { name: /AI에게는/ })).not.toBeInTheDocument();
    expect(container.querySelector(".decoration-dotted")).toBeNull();
  });

  it("renders markdown tables", () => {
    render(<MarkdownContent content={"| 안건 | 결정 |\n|---|---|\n| 일정 | 미기재 |"} />);
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "일정" })).toBeInTheDocument();
  });
});

describe("settings order", () => {
  it("puts 가명처리 확인 last, right after 알림", () => {
    expect(SETTINGS_SECTIONS.at(-1)).toBe("masking");
    expect(SETTINGS_SECTIONS.at(-2)).toBe("notifications");
  });
});

describe("workspace sub-folders", () => {
  it("keeps Korean and spaced folder names, and fails instead of falling back on an unsafe dir", () => {
    expect(safeWorkspaceDir("보고서/2026 자료")).toBe("보고서/2026 자료");
    expect(safeWorkspaceDir("../etc")).toBeNull();
    expect(safeWorkspaceDir("/abs")).toBeNull();
    expect(safeWorkspaceDir("a//b")).toBeNull();
    expect(safeWorkspaceDir("a/.hidden")).toBeNull();
    expect(safeWorkspaceDir("a\\b")).toBeNull();
    expect(safeWorkspaceDir("a\u0000b")).toBeNull();

    const korean = workspaceFileUrl("r", "요약.docx", "files", "보고서/2026 자료");
    expect(korean).toBe(
      "/api/conversations/r/workspace/%EC%9A%94%EC%95%BD.docx?section=files&dir=%EB%B3%B4%EA%B3%A0%EC%84%9C%2F2026+%EC%9E%90%EB%A3%8C",
    );
    expect(backendWorkspaceQuery(new URL(korean, "http://x").searchParams)).toBe(
      "?section=files&dir=%EB%B3%B4%EA%B3%A0%EC%84%9C%2F2026+%EC%9E%90%EB%A3%8C",
    );
    expect(backendWorkspaceQuery(new URLSearchParams("section=files&dir=../etc"))).toBeNull();
    expect(backendWorkspaceQuery(new URLSearchParams("dir=artifacts"))).toBeNull();
    expect(backendWorkspaceQuery(new URLSearchParams("section=downloads"))).toBe("?section=downloads");
    expect(backendWorkspaceQuery(new URLSearchParams(""))).toBe("");
    expect(workspaceFileQuery("files", "artifacts/abc")).toBe("?section=files&dir=artifacts%2Fabc");
    expect(workspacePreviewUrl("r", "a.docx", "downloads")).toBe(
      "/api/conversations/r/workspace/a.docx/preview?section=downloads",
    );
  });

  it("lists files with their folder and opens them with dir", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <WorkspaceFiles
          room="room-1"
          invoker={null}
          onSelect={onSelect}
          onClose={vi.fn()}
          docked={false}
          width={320}
        />
      </QueryClientProvider>,
    );
    const item = await screen.findByRole("button", { name: "artifacts/abc/v1.md" });
    await user.click(item);
    expect(onSelect).toHaveBeenCalledWith("v1.md", expect.any(HTMLElement), "files", "artifacts/abc");
    await waitFor(() => expect(screen.getByRole("button", { name: "notes.txt" })).toBeInTheDocument());
  });
});

describe("approval card source line", () => {
  const base = {
    id: "req-1",
    tool: "ext_fake_crm_lookup",
    kind: "external_mcp" as const,
    connector_id: "fake",
    connector_name: "e2e-crm",
    arguments: { phone: "010-0000-0001" },
    real_value_count: 1,
    seconds: 60,
    queue_index: 1,
    queue_total: 1,
    can_trust: false,
    already_trusted: false,
  };

  it("names the command file of a local connector and the host of a remote one", () => {
    const { rerender } = render(
      <CliToolRequest
        request={{ ...base, remote_host: null, source_detail: "fake_mcp.py" }}
        runner="Claude Code"
        room="room-1"
        run="run-1"
        disabled={false}
        onDecided={vi.fn()}
      />,
    );
    expect(screen.getByText("기기 안 연결 · fake_mcp.py")).toBeInTheDocument();
    rerender(
      <CliToolRequest
        request={{ ...base, remote_host: "mcp.example.com", source_detail: null }}
        runner="Claude Code"
        room="room-1"
        run="run-1"
        disabled={false}
        onDecided={vi.fn()}
      />,
    );
    expect(screen.getByText("원격 · mcp.example.com")).toBeInTheDocument();
  });
});

describe("markdown result offline images", () => {
  it("does not request a remote image and shows its alt text", () => {
    const { container } = render(
      <MarkdownContent content={"![회사 로고](https://example.com/a.png)"} />,
    );
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText(/회사 로고/)).toBeInTheDocument();
  });
});

describe("legacy folder cleanup notice", () => {
  it("shows the result once and acknowledges it", () => {
    const { rerender } = render(<WorkspaceNotice />);
    expect(toast).toHaveBeenCalledWith("예전 대화 폴더 2개를 정리했습니다(내보낸 파일 포함)");
    expect(toast).toHaveBeenCalledWith("폴더 1개는 지우지 못해 다음 실행 때 다시 정리합니다");
    expect(settingsState.mutate).toHaveBeenCalledWith({ ack_workspace_notice: true });
    rerender(<WorkspaceNotice />);
    expect(toast).toHaveBeenCalledTimes(2);
    expect(settingsState.mutate).toHaveBeenCalledTimes(1);
  });
});

describe("useDiscoveryDismissal StrictMode & unmount", () => {
  const items = [
    { slug: "ok-skill", kind: "skill", name: "ok", description: "", source: "discovered", enabled: false, status: "available", toggle_readonly: false, can_delete: false, trusted: false, env_keys: [], tool_names: [], children: [] },
    { slug: "bad-plugin", kind: "plugin", name: "bad", description: "", source: "discovered", enabled: false, status: "available", toggle_readonly: false, can_delete: false, trusted: false, env_keys: [], tool_names: [], children: [], failure_reason: "unreadable" },
  ] as ExtensionItem[];

  function ChildBanner({ onShownChange }: { onShownChange: (shown: boolean) => void }) {
    useEffect(() => {
      onShownChange(true);
      return () => onShownChange(false);
    }, [onShownChange]);
    return <div>banner</div>;
  }

  function Harness() {
    const { setCardShown } = useDiscoveryDismissal(items);
    return <ChildBanner onShownChange={setCardShown} />;
  }

  it("does not dismiss on StrictMode mount but dismisses shown items on real unmount", async () => {
    vi.mocked(dismissDiscovered).mockClear();
    const { unmount } = render(
      <StrictMode>
        <Harness />
      </StrictMode>,
    );
    await new Promise((r) => setTimeout(r, 20));
    expect(dismissDiscovered).not.toHaveBeenCalled();

    unmount();
    await waitFor(() => {
      expect(dismissDiscovered).toHaveBeenCalledTimes(1);
    });
    expect(dismissDiscovered).toHaveBeenCalledWith(["ok-skill"]);
  });
});
