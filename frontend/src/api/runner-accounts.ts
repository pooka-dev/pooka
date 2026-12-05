import { apiClient } from "@/lib/api-client";
import type { CliAccountStatus } from "./cli-accounts";
import type { RuntimeAccount } from "@/components/workbench/shared";

export type AccountEngine = "claude" | "codex";

export interface AddedAccount {
  id: string;
  label: string;
  created_at: string;
  active: boolean;
  signed_in: boolean;
  /** A run started with this account is still going; the server refuses removal until it ends. */
  in_use: boolean;
  account: RuntimeAccount | null;
}

export interface RunnerAccountList {
  engine: AccountEngine;
  /** null while the system default account is active. */
  active: string | null;
  accounts: AddedAccount[];
}

const base = (engine: AccountEngine) => `/workbench/runtime/runner-accounts/${engine}`;

export function readRunnerAccounts(engine: AccountEngine, signal?: AbortSignal) {
  return apiClient.get<RunnerAccountList>(base(engine), { signal });
}

/** Creates an account folder and starts the CLI's own sign-in in it. */
export function addRunnerAccount(engine: AccountEngine, label?: string) {
  return apiClient.post<{ account: AddedAccount; login: CliAccountStatus }>(base(engine), { label: label || null });
}

/** New runs use the chosen account; runs already in progress keep the account they started with. */
export function chooseRunnerAccount(engine: AccountEngine, account: string | null) {
  return apiClient.put<RunnerAccountList>(`${base(engine)}/active`, { account });
}

export function removeRunnerAccount(engine: AccountEngine, account: string) {
  return apiClient.delete<RunnerAccountList>(`${base(engine)}/${account}`);
}
