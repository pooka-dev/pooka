import { apiClient } from "@/lib/api-client";

export interface AnalyticsStatus {
  available: boolean;
  consent: "granted" | "denied" | null;
}

export function readAnalytics(signal?: AbortSignal) {
  return apiClient.get<AnalyticsStatus>("/workbench/analytics", { signal });
}

export function setAnalyticsConsent(granted: boolean) {
  return apiClient.put<AnalyticsStatus>("/workbench/analytics", { granted });
}

export function sendPageView(path: string) {
  return apiClient.post<void>("/workbench/analytics/page-views", { path });
}
