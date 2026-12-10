"use client";

import { useQuery } from "@tanstack/react-query";
import { readRuntimeDoctor } from "@/api/runtime-doctor";
import { useAuthStore } from "@/stores";

// The last report stays in memory while the app runs, so reopening a room or returning to the
// window rereads it in the background instead of showing the check again. Account, key and
// model changes still invalidate this key and reread it at once.
export const RUNTIME_DOCTOR_STALE_MS = 5 * 60_000;
const RUNTIME_DOCTOR_KEEP_MS = 60 * 60_000;

export function runtimeDoctorKey(userId: string | undefined) {
  return ["workbench", userId, "runtime/doctor"] as const;
}

export function useRuntimeDoctor(enabled = true) {
  const userId = useAuthStore((state) => state.user?.id);
  return useQuery({
    queryKey: runtimeDoctorKey(userId),
    enabled,
    queryFn: ({ signal }) => readRuntimeDoctor(signal),
    staleTime: RUNTIME_DOCTOR_STALE_MS,
    gcTime: RUNTIME_DOCTOR_KEEP_MS,
    refetchOnWindowFocus: true,
    retry: false,
  });
}

/** True only while no report is on hand; a background reread keeps the last one showing. */
export function runtimeDoctorChecking(query: { isPending: boolean; isFetching: boolean; data: unknown; isError: boolean }) {
  return query.isPending || (query.isFetching && (query.data === undefined || query.isError));
}
