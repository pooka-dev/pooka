import { apiClient } from "@/lib/api-client";
import type { User } from "@/types";

export function completeDesktopSetup(browser: "ego-lite" | "chrome") {
  return apiClient.patch<User>("/users/me", { monitor_browser: browser, onboarding_completed_at: new Date().toISOString() });
}

/** The browser new web schedules and agent page reads start with. */
export function chooseMonitorBrowser(browser: "ego-lite" | "chrome") {
  return apiClient.patch<User>("/users/me", { monitor_browser: browser });
}
