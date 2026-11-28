import { apiClient } from "@/lib/api-client";
import type { HealthResponse } from "@/types/api";

export function getHealth() {
  return apiClient.get<HealthResponse>("/health");
}
