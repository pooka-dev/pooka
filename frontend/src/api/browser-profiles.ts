import { apiClient } from "@/lib/api-client";

export interface EgoProfile {
  id: string;
  name: string;
  default: boolean;
}

export interface ImportableProfile {
  browser: string;
  browser_name: string;
  profile: string;
  name: string;
  email: string | null;
}

export interface BrowserProfiles {
  available: boolean;
  chosen: string | null;
  profiles: EgoProfile[];
  importable: ImportableProfile[];
}

export function readBrowserProfiles(signal?: AbortSignal) {
  return apiClient.get<BrowserProfiles>("/workbench/runtime/browser-profiles", { signal });
}

export function chooseBrowserProfile(profile: string | null) {
  return apiClient.put<BrowserProfiles>("/workbench/runtime/browser-profile", { profile });
}

export function importBrowserProfile(browser: string, profile: string) {
  return apiClient.post<BrowserProfiles>("/workbench/runtime/browser-profiles/import", { browser, profile });
}

/** Opens the POOKA-only Chrome work profile so the user can sign in to sites ahead of reads. */
export function openChromeProfile() {
  return apiClient.post<{ status: string }>("/workbench/runtime/chrome-profile");
}
