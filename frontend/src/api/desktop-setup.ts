import { apiClient } from "@/lib/api-client";
import type { User } from "@/types";

export function completeDesktopSetup() {
  return apiClient.patch<User>("/users/me", { onboarding_completed_at: new Date().toISOString() });
}
