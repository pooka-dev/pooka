import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { CliAccountStatus } from "@/api/cli-accounts";
import { apiClient } from "@/lib/api-client";
import { CliConnect } from "./cli-connect";
import type { RuntimeInfo } from "./shared";

afterEach(() => vi.restoreAllMocks());

const login = "/workbench/runtime/cli-accounts/codex/login";
const signIn = "https://auth.openai.com/oauth/authorize?client_id=app";

function codex(overrides: Partial<RuntimeInfo> = {}): RuntimeInfo & { id: "codex" } {
  return {
    label: "Codex CLI",
    installed: true,
    auth: "not_configured",
    protocol: "ready",
    protected: false,
    available: false,
    location: "external",
    install_url: "https://developers.openai.com/codex/cli/",
    detail: "codex login으로 ChatGPT 계정에 로그인하세요.",
    model: null,
    ...overrides,
    id: "codex",
  };
}

function status(state: CliAccountStatus["state"], url: string | null = null): CliAccountStatus {
  return { engine: "codex", state, url, detail: null };
}

function show(runtime: RuntimeInfo & { id: "codex" }, allowDisconnect = false) {
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(
    <QueryClientProvider client={client}>
      <CliConnect runtime={runtime} allowDisconnect={allowDisconnect} />
    </QueryClientProvider>,
  );
  return invalidate;
}

it("starts the CLI's own sign-in, links the sign-in page and rereads the runtime once connected", async () => {
  const replies = [status("idle"), status("waiting", signIn), status("connected")];
  vi.spyOn(apiClient, "get").mockImplementation(async () => replies.shift() ?? status("connected"));
  const post = vi.spyOn(apiClient, "post").mockResolvedValue(status("waiting"));
  const invalidate = show(codex());

  expect(await screen.findByText("Codex CLI 계정 연결이 필요합니다.")).toBeVisible();
  expect(screen.queryByText(/codex login/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Codex CLI 연결" }));

  await waitFor(() => expect(post).toHaveBeenCalledWith(login));
  expect(await screen.findByText("브라우저에서 Codex CLI 로그인을 마치면 자동으로 연결됩니다.")).toBeVisible();
  await waitFor(() => expect(screen.getByRole("button", { name: "연결 취소" })).toHaveFocus());
  expect(await screen.findByRole("link", { name: "로그인 페이지 열기" }, { timeout: 3000 }))
    .toHaveAttribute("href", signIn);
  await waitFor(() => expect(invalidate).toHaveBeenCalledWith({
    queryKey: ["workbench", undefined, "runtime/doctor"],
  }), { timeout: 4000 });
});

it("cancels a waiting sign-in and returns to the connect button", async () => {
  vi.spyOn(apiClient, "get").mockResolvedValue(status("waiting"));
  const remove = vi.spyOn(apiClient, "delete").mockResolvedValue(status("idle"));
  show(codex());

  fireEvent.click(await screen.findByRole("button", { name: "연결 취소" }));

  await waitFor(() => expect(remove).toHaveBeenCalledWith(login));
  await waitFor(() => expect(screen.getByRole("button", { name: "Codex CLI 연결" })).toHaveFocus());
});

it("disconnects a connected CLI in settings only after confirming", async () => {
  vi.spyOn(apiClient, "get").mockResolvedValue(status("idle"));
  const remove = vi.spyOn(apiClient, "delete").mockResolvedValue(status("idle"));
  show(codex({ available: true, auth: "configured" }), true);

  expect(await screen.findByText("계정 연결됨")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "연결 해제" }));
  const dialog = screen.getByRole("dialog", { name: "Codex CLI 연결을 해제할까요?" });
  expect(within(dialog).getByRole("button", { name: "취소" })).toHaveFocus();
  expect(remove).not.toHaveBeenCalled();
  fireEvent.click(within(dialog).getByRole("button", { name: "연결 해제" }));

  await waitFor(() => expect(remove).toHaveBeenCalledWith("/workbench/runtime/cli-accounts/codex"));
});

it("keeps disconnect out of the chat and points a missing or outdated CLI to its guide", async () => {
  vi.spyOn(apiClient, "get").mockResolvedValue(status("idle"));
  const { unmount } = render(
    <QueryClientProvider client={new QueryClient()}>
      <CliConnect runtime={codex({ available: true, auth: "configured" })} />
    </QueryClientProvider>,
  );
  expect(await screen.findByText("계정 연결됨")).toBeVisible();
  expect(screen.queryByRole("button", { name: "연결 해제" })).toBeNull();
  unmount();

  show(codex({ installed: false, detail: "codex 실행 파일을 찾을 수 없습니다." }));
  expect(await screen.findByRole("link", { name: "설치 안내" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Codex CLI 연결" })).toBeNull();
});

it("passes a code the Claude sign-in page shows back to the waiting CLI", async () => {
  vi.spyOn(apiClient, "get").mockResolvedValue({ ...status("waiting"), engine: "claude" });
  const post = vi.spyOn(apiClient, "post").mockResolvedValue({ ...status("waiting"), engine: "claude" });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <CliConnect runtime={{ ...codex({ label: "Claude Code" }), id: "claude" }} />
    </QueryClientProvider>,
  );
  fireEvent.click(await screen.findByText("브라우저에 로그인 코드가 표시되나요?"));
  fireEvent.change(screen.getByRole("textbox", { name: "로그인 코드" }), { target: { value: " pasted#code " } });
  fireEvent.click(screen.getByRole("button", { name: "코드 보내기" }));
  await waitFor(() => expect(post).toHaveBeenCalledWith(
    "/workbench/runtime/cli-accounts/claude/login/code", { code: "pasted#code" },
  ));
  await waitFor(() => expect(screen.getByRole("textbox", { name: "로그인 코드" })).toHaveValue(""));
});

it("opens the terminal sign-in and checks the runtime again until it connects", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    vi.spyOn(apiClient, "get").mockResolvedValue(status("idle"));
    const post = vi.spyOn(apiClient, "post").mockResolvedValue(status("idle"));
    const invalidate = show(codex());
    fireEvent.click(await screen.findByRole("button", { name: "터미널에서 연결" }));
    await waitFor(() => expect(post).toHaveBeenCalledWith("/workbench/runtime/cli-accounts/codex/terminal"));
    expect(await screen.findByText("터미널에서 Codex CLI 로그인을 마치면 자동으로 확인합니다.")).toBeVisible();
    invalidate.mockClear();
    await vi.advanceTimersByTimeAsync(5_100);
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["workbench", undefined, "runtime/doctor"] });
  } finally {
    vi.useRealTimers();
  }
});

it("connects Antigravity CLI only through the terminal and leaves its sign-out to the CLI", async () => {
  vi.spyOn(apiClient, "get").mockResolvedValue({ ...status("idle"), engine: "agy" });
  const post = vi.spyOn(apiClient, "post").mockResolvedValue({ ...status("idle"), engine: "agy" });
  const agy = { ...codex({ label: "Antigravity CLI" }), id: "agy" as const };
  const { unmount } = render(
    <QueryClientProvider client={new QueryClient()}>
      <CliConnect runtime={agy} allowDisconnect />
    </QueryClientProvider>,
  );
  expect(await screen.findByText("Antigravity CLI 계정 연결이 필요합니다.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Antigravity CLI 연결" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "터미널에서 연결" }));
  await waitFor(() => expect(post).toHaveBeenCalledWith("/workbench/runtime/cli-accounts/agy/terminal"));
  unmount();

  render(
    <QueryClientProvider client={new QueryClient()}>
      <CliConnect runtime={{ ...agy, available: true, auth: "configured" }} allowDisconnect />
    </QueryClientProvider>,
  );
  expect(await screen.findByText("계정 연결됨")).toBeVisible();
  expect(screen.queryByRole("button", { name: "연결 해제" })).toBeNull();
  expect(screen.getByText("Antigravity CLI의 로그인 해제는 Antigravity CLI에서 직접 하세요.")).toBeVisible();
});

it("installs a missing CLI from the terminal and moves on to signing in once it is found", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    vi.spyOn(apiClient, "get").mockResolvedValue(status("idle"));
    const post = vi.spyOn(apiClient, "post").mockResolvedValue(status("idle"));
    const command = "curl -fsSL https://chatgpt.com/codex/install.sh | sh";
    const client = new QueryClient();
    const invalidate = vi.spyOn(client, "invalidateQueries");
    const missing = codex({ installed: false, install_command: command, detail: "Codex CLI가 설치되어 있지 않습니다." });
    const { rerender } = render(
      <QueryClientProvider client={client}><CliConnect runtime={missing} /></QueryClientProvider>,
    );
    expect(screen.queryByRole("button", { name: "Codex CLI 연결" })).toBeNull();
    fireEvent.click(screen.getByText("설치 명령 보기"));
    expect(screen.getByText(command)).toBeVisible();

    fireEvent.click(await screen.findByRole("button", { name: "터미널에서 설치" }));
    await waitFor(() => expect(post).toHaveBeenCalledWith("/workbench/runtime/cli-accounts/codex/install"));
    expect(await screen.findByText("터미널에서 Codex CLI 설치를 마치면 자동으로 확인합니다.")).toBeVisible();
    invalidate.mockClear();
    await vi.advanceTimersByTimeAsync(5_100);
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["workbench", undefined, "runtime/doctor"] });

    rerender(<QueryClientProvider client={client}><CliConnect runtime={codex({ install_command: command })} /></QueryClientProvider>);
    expect(await screen.findByText("Codex CLI 계정 연결이 필요합니다.")).toBeVisible();
    await waitFor(() => expect(screen.getByRole("button", { name: "Codex CLI 연결" })).toHaveFocus());
    expect(screen.queryByText("설치 명령 보기")).toBeNull();
  } finally {
    vi.useRealTimers();
  }
});

it("offers an update from the terminal when the installed CLI is too old", async () => {
  vi.spyOn(apiClient, "get").mockResolvedValue(status("idle"));
  show(codex({ protocol: "unsupported", install_command: "curl -fsSL https://chatgpt.com/codex/install.sh | sh" }));
  expect(await screen.findByRole("button", { name: "터미널에서 업데이트" })).toBeVisible();
  expect(screen.getByRole("link", { name: "업데이트 안내" })).toBeVisible();
});
