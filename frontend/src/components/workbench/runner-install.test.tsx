import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { apiClient } from "@/lib/api-client";
import { EgoLiteInstall } from "./runner-install";
import type { RuntimeInfo } from "./shared";

afterEach(() => vi.restoreAllMocks());

const command = "curl -fsSL https://raw.githubusercontent.com/citrolabs/ego-lite/main/skills/ego-browser/scripts/install.sh | sh";

function egoLite(overrides: Partial<RuntimeInfo> = {}): RuntimeInfo {
  return {
    id: "ego-lite",
    label: "ego lite",
    installed: false,
    auth: "unknown",
    protocol: "unknown",
    protected: false,
    available: false,
    location: "local",
    install_url: "https://lite.ego.app/",
    install_command: command,
    detail: "ego lite가 설치되어 있지 않습니다. 터미널에서 설치한 뒤 ego lite 첫 설정을 마치고 다시 점검하세요.",
    model: null,
    ...overrides,
  };
}

function show(runtime: RuntimeInfo) {
  const client = new QueryClient();
  render(
    <QueryClientProvider client={client}>
      <EgoLiteInstall runtime={runtime} />
    </QueryClientProvider>,
  );
}

it("opens ego lite's official installer in the terminal and waits for its first-run setup", async () => {
  const post = vi.spyOn(apiClient, "post").mockResolvedValue(null);
  show(egoLite());

  expect(screen.getByRole("link", { name: "ego lite 공식 안내" })).toHaveAttribute("href", "https://lite.ego.app/");
  fireEvent.click(screen.getByRole("button", { name: "터미널에서 설치" }));
  await waitFor(() => expect(post).toHaveBeenCalledWith("/workbench/runtime/installers/ego-lite"));
  expect(await screen.findByText("터미널에서 ego lite 설치와 첫 설정을 마치면 자동으로 확인합니다.")).toBeVisible();
  expect(screen.getByRole("button", { name: "다시 점검" })).toBeVisible();
  expect(screen.getByText(command)).toBeInTheDocument();
});

it("keeps only the download page where ego lite publishes no install script", () => {
  show(egoLite({ install_command: null, detail: "ego lite가 설치되어 있지 않습니다. 공식 안내에서 내려받아 첫 설정을 마친 뒤 다시 점검하세요." }));
  expect(screen.queryByRole("button", { name: "터미널에서 설치" })).toBeNull();
  expect(screen.queryByText("설치 명령 보기")).toBeNull();
  expect(screen.getByRole("link", { name: "ego lite 공식 안내" })).toBeVisible();
});
