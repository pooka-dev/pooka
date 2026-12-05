import { apiClient } from "@/lib/api-client";

/** Opens the terminal on ego lite's official macOS installer. The user confirms it there. */
export function openEgoLiteInstall() {
  return apiClient.post<void>("/workbench/runtime/installers/ego-lite");
}
