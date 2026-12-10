import { apiClient } from "@/lib/api-client";
import type { Doctor } from "@/components/workbench/shared";

/** Read the installed runners, their sign-in state and models. Each call probes every CLI. */
export function readRuntimeDoctor(signal?: AbortSignal) {
  return apiClient.get<Doctor>("/workbench/runtime/doctor", { signal });
}
