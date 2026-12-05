/** Chat runners that use the user's own provider API key (ADR 0028). */
export type ApiRunner = "anthropic" | "openai" | "google";

export const API_RUNNERS: readonly ApiRunner[] = ["anthropic", "openai", "google"];

export function isApiRunner(id: string): id is ApiRunner {
  return (API_RUNNERS as readonly string[]).includes(id);
}

export interface ApiKeyStatus {
  engine: ApiRunner;
  connected: boolean;
  hint?: string | null;
  models?: string[] | null;
}

export type ApiKeyResult = { status: ApiKeyStatus } | { error: string };

interface ApiKeyBridge {
  saveApiKey: (engine: ApiRunner, key: string) => Promise<ApiKeyResult>;
  removeApiKey: (engine: ApiRunner) => Promise<ApiKeyResult>;
}

/**
 * The desktop main process keeps keys in the OS keychain and hands them to the local server.
 * The app screen sends a key once to save it and never receives it back.
 */
export function apiKeyBridge(): ApiKeyBridge | undefined {
  if (typeof window === "undefined") return undefined;
  const bridge = (window as Window & { agentKitDesktop?: Partial<ApiKeyBridge> }).agentKitDesktop;
  return bridge?.saveApiKey && bridge.removeApiKey
    ? { saveApiKey: bridge.saveApiKey, removeApiKey: bridge.removeApiKey }
    : undefined;
}

async function settle(result: Promise<ApiKeyResult>) {
  const value = await result;
  if ("error" in value) throw new Error(value.error);
  return value.status;
}

export function saveApiKey(engine: ApiRunner, key: string) {
  const bridge = apiKeyBridge();
  if (!bridge) return Promise.reject(new Error("API 키는 데스크톱 앱에서만 연결할 수 있습니다."));
  return settle(bridge.saveApiKey(engine, key));
}

export function removeApiKey(engine: ApiRunner) {
  const bridge = apiKeyBridge();
  if (!bridge) return Promise.reject(new Error("API 키는 데스크톱 앱에서만 연결할 수 있습니다."));
  return settle(bridge.removeApiKey(engine));
}
