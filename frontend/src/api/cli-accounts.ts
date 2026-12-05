import { apiClient } from "@/lib/api-client";

export type CliAccountEngine = "codex" | "claude" | "agy";

export interface CliAccountStatus {
  engine: CliAccountEngine;
  state: "idle" | "waiting" | "connected" | "failed";
  url: string | null;
  detail: string | null;
  /** The added account this sign-in belongs to; null is the system default. */
  account?: string | null;
}

const login = (engine: CliAccountEngine) => `/workbench/runtime/cli-accounts/${engine}/login`;

export function readCliLogin(engine: CliAccountEngine, signal?: AbortSignal) {
  return apiClient.get<CliAccountStatus>(login(engine), { signal });
}

/** Signs in the system default, or one added account's own folder when `account` is given. */
export function startCliLogin(engine: CliAccountEngine, account?: string | null) {
  return account
    ? apiClient.post<CliAccountStatus>(`/workbench/runtime/runner-accounts/${engine}/${account}/login`)
    : apiClient.post<CliAccountStatus>(login(engine));
}

export function cancelCliLogin(engine: CliAccountEngine) {
  return apiClient.delete<CliAccountStatus>(login(engine));
}

export function openCliTerminal(engine: CliAccountEngine) {
  return apiClient.post<CliAccountStatus>(`/workbench/runtime/cli-accounts/${engine}/terminal`);
}

/** Opens the terminal on the vendor's official installer, which asks the user before it runs. */
export function openCliInstall(engine: CliAccountEngine) {
  return apiClient.post<CliAccountStatus>(`/workbench/runtime/cli-accounts/${engine}/install`);
}

export function disconnectCliAccount(engine: CliAccountEngine) {
  return apiClient.delete<CliAccountStatus>(`/workbench/runtime/cli-accounts/${engine}`);
}

export function submitCliLoginCode(engine: CliAccountEngine, code: string) {
  return apiClient.post<CliAccountStatus>(`${login(engine)}/code`, { code });
}
