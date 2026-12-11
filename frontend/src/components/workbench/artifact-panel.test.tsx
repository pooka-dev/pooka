import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ArtifactCard } from "./artifact-card";
import { ArtifactPanel, buildSandboxedHtmlSrcDoc } from "./artifact-panel";

vi.mock("@/api/artifacts", async () => {
  return {
    fetchArtifactVersion: vi.fn(async (_room: string, _id: string, ver: number) => ({
      artifact_id: "art-1",
      title: "임대차 보고서",
      kind: "markdown",
      version: ver,
      origin: ver === 2 ? "user_edit" : "assistant",
      evicted: ver === 1,
      too_large: false,
      content: ver === 1 ? null : "# v2\n담당자 김민지",
    })),
    fetchArtifactDiff: vi.fn(async () => ({
      artifact_id: "art-1",
      from_version: 1,
      to_version: 2,
      lines: ["-old", "+new"],
    })),
    saveArtifactEdit: vi.fn(async () => ({
      id: "art-1",
      title: "임대차 보고서",
      kind: "markdown",
      current_version: 3,
      export_formats: ["md", "html"],
      updated_at: "2026-12-11T00:00:00Z",
      versions: [],
    })),
    exportArtifact: vi.fn(async () => ({
      filename: "임대차 보고서.md",
      path: "/tmp/downloads/임대차 보고서.md",
      folder: "/tmp/downloads",
    })),
  };
});

vi.mock("@/api/extensions", () => ({
  fetchRoomPseudonymMap: vi.fn(async () => ({
    enabled: true,
    entries: [{ token: "[P1#a7c2]", original: "김민지", kind: "PER" }],
  })),
}));

const sampleArtifact = {
  id: "art-1",
  title: "임대차 보고서",
  kind: "markdown",
  current_version: 2,
  export_formats: ["md", "html"],
  updated_at: "2026-12-11T00:00:00Z",
  versions: [
    { version: 1, origin: "assistant", size_bytes: 100, evicted: true, created_at: "2026-12-11T00:00:00Z" },
    { version: 2, origin: "user_edit", size_bytes: 120, evicted: false, created_at: "2026-12-11T00:01:00Z" },
  ],
};

describe("Phase 2 ArtifactCard & ArtifactPanel", () => {
  it("injects strict offline CSP into HTML srcDoc and resists comment bypass", () => {
    const doc = buildSandboxedHtmlSrcDoc("<h1>Hello</h1>");
    expect(doc).toContain("default-src 'none'");
    expect(doc).toContain("<h1>Hello</h1>");

    const tricked = buildSandboxedHtmlSrcDoc("<!-- <head> --><html><head><title>X</title></head><body>Hi</body></html>");
    const headIdx = tricked.indexOf("<html><head>");
    const cspIdx = tricked.indexOf("Content-Security-Policy");
    expect(headIdx).toBeGreaterThan(-1);
    expect(cspIdx).toBeGreaterThan(headIdx);
  });

  it("renders ArtifactCard and toggles panel", async () => {
    const user = userEvent.setup();
    const onToggle = vi.fn();
    render(
      <ArtifactCard
        artifact={sampleArtifact}
        justUpdated={true}
        panelOpen={false}
        onTogglePanel={onToggle}
      />,
    );
    expect(screen.getByText("방금 갱신")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /패널 열기/ }));
    expect(onToggle).toHaveBeenCalledTimes(1);
  });

  it("renders ArtifactPanel with version dropdown, pseudonym tooltip, export toast, and evicted version guard", async () => {
    const user = userEvent.setup();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <ArtifactPanel
          room="room-1"
          artifact={sampleArtifact}
          permissionLevel={3}
          onClose={vi.fn()}
          onRequestRevert={vi.fn()}
        />
      </QueryClientProvider>,
    );

    await waitFor(() =>
      expect(screen.getByRole("button", { name: /AI에게는 \[P1#a7c2\]로 보냈습니다/ })).toBeInTheDocument(),
    );
    expect(screen.getByRole("heading", { name: "v2" })).toBeInTheDocument();

    // Multi-format export buttons for markdown
    await user.click(screen.getByRole("button", { name: /MD으로 내보내기/ }));
    await waitFor(() =>
      expect(screen.getByText("임대차 보고서.md을 downloads에 저장했습니다")).toBeInTheDocument(),
    );

    // Switch to evicted v1 -> shows evicted message and disables revert
    await user.selectOptions(screen.getByLabelText("버전"), "1");
    await waitFor(() => expect(screen.getByText("공간 확보로 삭제됨")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: /v1으로 되돌리기 요청/ })).toBeDisabled();
  });
});
