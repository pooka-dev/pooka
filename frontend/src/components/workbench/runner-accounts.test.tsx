import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { RunnerAccountList } from "@/api/runner-accounts";
import { apiClient } from "@/lib/api-client";
import { CliConnect } from "./cli-connect";
import { RunnerAccounts } from "./runner-accounts";
import type { RuntimeInfo } from "./shared";

afterEach(() => vi.restoreAllMocks());

const base = "/workbench/runtime/runner-accounts/codex";

function codex(overrides: Partial<RuntimeInfo> = {}): RuntimeInfo & { id: "codex" } {
  return {
    label: "Codex CLI",
    installed: true,
    auth: "configured",
    protocol: "ready",
    protected: false,
    available: true,
    location: "local",
    install_url: null,
    detail: "",
    model: null,
    account: { source: "system", email: "me@example.com", plan: "plus", method: "chatgpt" },
    ...overrides,
    id: "codex",
  };
}

const listing = (overrides: Partial<RunnerAccountList> = {}): RunnerAccountList => ({
  engine: "codex",
  active: null,
  accounts: [
    {
      id: "a1b2c3d4e5f60718",
      label: "Work",
      created_at: "2026-12-06T00:00:00+00:00",
      active: false,
      signed_in: true,
      in_use: false,
      account: { source: "system", email: "work@example.com", plan: "pro", method: "chatgpt" },
    },
    {
      id: "0123456789abcdef",
      label: "Spare",
      created_at: "2026-12-06T00:00:00+00:00",
      active: false,
      signed_in: false,
      in_use: false,
      account: null,
    },
  ],
  ...overrides,
});

function show(node: React.ReactNode) {
  const client = new QueryClient();
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
}

it("lists the system default and added accounts and switches to a signed-in one", async () => {
  vi.spyOn(apiClient, "get").mockImplementation(async (path: string) => {
    if (path === base) return listing();
    return { engine: "codex", state: "idle", url: null, detail: null };
  });
  const put = vi.spyOn(apiClient, "put").mockResolvedValue(listing({ active: "a1b2c3d4e5f60718" }));
  show(<RunnerAccounts runtime={codex()} />);

  const system = await screen.findByTestId("runner-account-codex-system");
  expect(system).toHaveTextContent("시스템 기본값");
  expect(system).toHaveTextContent("활성");
  expect(system).toHaveTextContent("me@example.com · ChatGPT 계정 · Plus");
  const work = await screen.findByTestId("runner-account-codex-a1b2c3d4e5f60718");
  expect(work).toHaveTextContent("work@example.com · ChatGPT 계정 · Pro");
  const spare = screen.getByTestId("runner-account-codex-0123456789abcdef");
  expect(spare).toHaveTextContent("로그인이 필요합니다.");
  expect(within(spare).queryByRole("button", { name: "사용" })).toBeNull();

  fireEvent.click(within(work).getByRole("button", { name: "사용" }));
  await waitFor(() => expect(put).toHaveBeenCalledWith(`${base}/active`, { account: "a1b2c3d4e5f60718" }));
  await waitFor(() => expect(screen.getByTestId("runner-account-codex-a1b2c3d4e5f60718")).toHaveTextContent("활성"));
});

it("adds an account and signs in to its own folder", async () => {
  vi.spyOn(apiClient, "get").mockImplementation(async (path: string) => {
    if (path === base) return listing({ accounts: [] });
    return { engine: "codex", state: "idle", url: null, detail: null };
  });
  const post = vi.spyOn(apiClient, "post").mockImplementation(async (path: string) => {
    if (path === base) {
      return {
        account: listing().accounts[1],
        login: { engine: "codex", state: "waiting", url: "https://auth.openai.com/x", detail: null, account: "0123456789abcdef" },
      };
    }
    return { engine: "codex", state: "waiting", url: null, detail: null, account: "0123456789abcdef" };
  });
  show(<RunnerAccounts runtime={codex()} />);
  fireEvent.click(await screen.findByRole("button", { name: "계정 추가" }));
  await waitFor(() => expect(post).toHaveBeenCalledWith(base, { label: null }));
});

it("removing an account asks first", async () => {
  vi.spyOn(apiClient, "get").mockImplementation(async (path: string) => {
    if (path === base) return listing();
    return { engine: "codex", state: "idle", url: null, detail: null };
  });
  const remove = vi.spyOn(apiClient, "delete").mockResolvedValue(listing({ accounts: listing().accounts.slice(0, 1) }));
  show(<RunnerAccounts runtime={codex()} />);
  const spare = await screen.findByTestId("runner-account-codex-0123456789abcdef");
  fireEvent.click(within(spare).getByRole("button", { name: "삭제" }));
  expect(remove).not.toHaveBeenCalled();
  fireEvent.click(await screen.findByRole("button", { name: "삭제", hidden: false, description: undefined }));
  await waitFor(() => expect(remove).toHaveBeenCalledWith(`${base}/0123456789abcdef`));
});

it("with an added account active, connect signs that account in and never offers disconnect", async () => {
  vi.spyOn(apiClient, "get").mockResolvedValue({ engine: "codex", state: "idle", url: null, detail: null });
  const post = vi.spyOn(apiClient, "post").mockResolvedValue({ engine: "codex", state: "waiting", url: null, detail: null });
  const added = { source: "added" as const, id: "0123456789abcdef", label: "Spare" };
  show(<CliConnect runtime={codex({ auth: "not_configured", available: false, account: added })} allowDisconnect />);
  fireEvent.click(await screen.findByRole("button", { name: "Codex CLI 연결" }));
  await waitFor(() => expect(post).toHaveBeenCalledWith(`${base}/0123456789abcdef/login`));
  expect(screen.queryByRole("button", { name: "터미널에서 연결" })).toBeNull();
});

it("the connect panel ignores another account's sign-in", async () => {
  vi.spyOn(apiClient, "get").mockResolvedValue({
    engine: "codex", state: "waiting", url: "https://auth.openai.com/x", detail: null, account: "0123456789abcdef",
  });
  show(<CliConnect runtime={codex({ auth: "not_configured", available: false, account: null })} allowDisconnect />);
  expect(await screen.findByRole("button", { name: "Codex CLI 연결" })).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "로그인 페이지 열기" })).toBeNull();
});

it("lets the user cancel another account's sign-in from the connect panel and the system row", async () => {
  vi.spyOn(apiClient, "get").mockImplementation(async (path: string) => {
    if (path === base) return listing({ active: "a1b2c3d4e5f60718" });
    return { engine: "codex", state: "waiting", url: null, detail: null, account: null };
  });
  const cancel = vi.spyOn(apiClient, "delete").mockResolvedValue({ engine: "codex", state: "idle", url: null, detail: null });
  const added = { source: "added" as const, id: "a1b2c3d4e5f60718", label: "Work" };
  show(<CliConnect runtime={codex({ account: added })} allowDisconnect />);
  fireEvent.click(await screen.findByRole("button", { name: "그 로그인 취소" }));
  await waitFor(() => expect(cancel).toHaveBeenCalledWith("/workbench/runtime/cli-accounts/codex/login"));
});

it("keeps the delete button off for an inactive account a run still uses", async () => {
  const busy = listing();
  busy.accounts = busy.accounts.map((account, index) => (index === 0 ? { ...account, in_use: true } : account));
  vi.spyOn(apiClient, "get").mockImplementation(async (path: string) => {
    if (path === base) return busy;
    return { engine: "codex", state: "idle", url: null, detail: null };
  });
  show(<RunnerAccounts runtime={codex()} />);

  const work = await screen.findByTestId("runner-account-codex-a1b2c3d4e5f60718");
  expect(within(work).getByRole("button", { name: "삭제" })).toBeDisabled();
  const spare = screen.getByTestId("runner-account-codex-0123456789abcdef");
  expect(within(spare).getByRole("button", { name: "삭제" })).toBeEnabled();
});
