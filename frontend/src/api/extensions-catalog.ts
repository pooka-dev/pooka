import { apiClient } from "@/lib/api-client";

export interface ExtensionChild {
  slug: string;
  kind: string;
  name: string;
  description: string;
  enabled: boolean;
  status: string;
  trusted: boolean;
  transport?: string | null;
  remote_host?: string | null;
  env_keys: string[];
  tool_names: string[];
}

export interface ExtensionItem {
  slug: string;
  kind: "skill" | "connector" | "plugin" | string;
  name: string;
  description: string;
  source: string;
  source_path?: string | null;
  enabled: boolean;
  status: string;
  toggle_readonly: boolean;
  can_delete: boolean;
  trusted: boolean;
  transport?: string | null;
  remote_host?: string | null;
  env_keys: string[];
  tool_names: string[];
  children: ExtensionChild[];
  /** Set on discovered items that cannot be enabled; such items are not counted by the banner. */
  failure_reason?: DiscoveryFailureReason | null;
}

export type DiscoveryFailureReason = "folder_missing" | "unreadable" | "import_failed";

export interface DiscoveryFailure {
  slug: string;
  name: string;
  reason: DiscoveryFailureReason | string;
}

export interface DiscoveryEnableResult {
  added: number;
  skipped: number;
  items: string[];
  failed?: number;
  failures?: DiscoveryFailure[];
}

export interface RunnerSupport {
  id: string;
  label: string;
  version?: string | null;
  status: "all" | "needs_update" | "needs_install" | "needs_login" | "not_connected" | "unsupported" | string;
  detail: string;
}

export interface ExtensionsCatalog {
  default_permission_level: 1 | 2 | 3 | 4 | 5;
  discovered: ExtensionItem[];
  enabled: ExtensionItem[];
  disabled: ExtensionItem[];
  runners: RunnerSupport[];
  enabled_top_level_count: number;
}

export interface PreviewCandidate {
  slug: string;
  kind: string;
  name: string;
  description?: string;
  transport?: string | null;
  remote_host?: string | null;
  command_preview?: string | null;
  env_keys: string[];
  auth_state: string;
  tools: string[];
}

export interface SingleBoxPreview {
  input_kind: string;
  connectors: PreviewCandidate[];
  skills: PreviewCandidate[];
  skipped_hooks: number;
  skipped_executables: number;
}

export interface PluginImportSummary {
  slug: string;
  name: string;
  description: string;
  format: string;
  skills: { slug: string; name: string; description?: string }[];
  connectors: {
    slug: string;
    name: string;
    transport?: string | null;
    remote_host?: string | null;
    env_keys: string[];
  }[];
  skipped_hooks: number;
  skipped_executables: number;
  committed: boolean;
}

export function fetchExtensionsCatalog(signal?: AbortSignal) {
  return apiClient.get<ExtensionsCatalog>("/workbench/extensions", { signal });
}

export function previewSingleBox(text: string) {
  return apiClient.post<SingleBoxPreview>("/workbench/extensions/preview", { text });
}

export function addSingleBox(text: string) {
  return apiClient.post<{ added: number; skipped: number; items: string[] }>(
    "/workbench/extensions/add",
    { text },
  );
}

export async function uploadPluginArchive(file: File, commit: boolean): Promise<PluginImportSummary> {
  const form = new FormData();
  form.append("file", file);
  form.append("commit", String(commit));
  const res = await fetch("/api/workbench/extensions/import-plugin", {
    method: "POST",
    body: form,
    credentials: "include",
  });
  if (!res.ok) {
    const err = await res.json().catch(() => null);
    throw new Error(typeof err?.detail === "string" ? err.detail : "플러그인을 확인하지 못했습니다.");
  }
  return res.json();
}

export function enableAllDiscovered() {
  return apiClient.post<DiscoveryEnableResult>(
    "/workbench/extensions/discovery/enable-all",
    {},
  );
}

export function enableDiscoveredExtension(slug: string) {
  return apiClient.post<DiscoveryEnableResult>(
    `/workbench/extensions/discovery/enable/${encodeURIComponent(slug)}`,
    {},
  );
}

export function importPluginFolder(folderPath: string, commit: boolean) {
  return apiClient.post<PluginImportSummary>("/workbench/extensions/import-plugin-folder", {
    folder_path: folderPath,
    commit,
  });
}

export function probeExtension(slug: string) {
  return apiClient.post<{
    slug: string;
    auth_state: string;
    tools: { name: string; description: string }[];
    error?: string | null;
  }>(`/workbench/extensions/${encodeURIComponent(slug)}/probe`, {});
}

export function reloginExtension(slug: string) {
  return apiClient.post<{
    slug: string;
    auth_state: string;
    tools: { name: string; description: string }[];
    error?: string | null;
  }>(`/workbench/extensions/${encodeURIComponent(slug)}/relogin`, {});
}

export function dismissDiscovered(slugs: string[] = []) {
  return apiClient.post<{ dismissed: number }>("/workbench/extensions/discovery/dismiss", {
    slugs,
  });
}

export function toggleExtension(slug: string, enabled: boolean) {
  return apiClient.put<{ slug: string; enabled: boolean }>(
    `/workbench/extensions/${encodeURIComponent(slug)}/toggle`,
    { enabled },
  );
}

export function trustExtension(slug: string, trusted: boolean) {
  return apiClient.put<{ slug: string; trusted: boolean }>(
    `/workbench/extensions/${encodeURIComponent(slug)}/trust`,
    { trusted },
  );
}

export async function deleteExtension(slug: string) {
  const res = await apiClient.delete<{ deleted: boolean; deleted_slugs?: string[] }>(
    `/workbench/extensions/${encodeURIComponent(slug)}`,
  );
  // Purge OS keychain entries for parent AND any child connectors in Electron desktop mode (R2-B #4).
  const bridge =
    typeof window !== "undefined"
      ? (window as unknown as {
          agentKitDesktop?: {
            removeExtensionSecrets?: (s: string) => Promise<unknown>;
          };
        }).agentKitDesktop
      : undefined;
  if (bridge?.removeExtensionSecrets) {
    const slugs = res.deleted_slugs?.length ? res.deleted_slugs : [slug];
    for (const targetSlug of slugs) {
      await bridge.removeExtensionSecrets(targetSlug).catch(() => {});
    }
  }
  return res;
}

export async function configureExtensionSecrets(slug: string, values: Record<string, string>) {
  // Persist encrypted in OS keychain via Electron IPC when running in desktop mode (A9/B9).
  const bridge =
    typeof window !== "undefined"
      ? (window as unknown as {
          agentKitDesktop?: {
            saveExtensionSecrets?: (s: string, v: Record<string, string>) => Promise<unknown>;
          };
        }).agentKitDesktop
      : undefined;
  if (bridge?.saveExtensionSecrets) {
    await bridge.saveExtensionSecrets(slug, values);
  }
  return apiClient.post<{ slug: string; auth_state: string }>(
    `/workbench/extensions/${encodeURIComponent(slug)}/configure`,
    { values },
  );
}
