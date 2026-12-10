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

/**
 * `fresh` rereads on every mount (setup guide, runtime settings), where the user goes to confirm a
 * change made outside the app; the composer reuses the kept report.
 */
export function useRuntimeDoctor({ enabled = true, fresh = false }: { enabled?: boolean; fresh?: boolean } = {}) {
  const userId = useAuthStore((state) => state.user?.id);
  return useQuery({
    queryKey: runtimeDoctorKey(userId),
    enabled,
    queryFn: ({ signal }) => readRuntimeDoctor(signal),
    staleTime: RUNTIME_DOCTOR_STALE_MS,
    gcTime: RUNTIME_DOCTOR_KEEP_MS,
    refetchOnWindowFocus: true,
    refetchOnMount: fresh ? "always" : true,
    retry: false,
  });
}

/** A failed reread does not block the composer while an earlier report is on hand; the server rechecks on send. */
export function runtimeDoctorError(query: { data: unknown; error: Error | null }) {
  return query.data === undefined ? query.error : null;
}

/** True only while no report is on hand; a background reread keeps the last one showing. */
export function runtimeDoctorChecking(query: { isPending: boolean; isFetching: boolean; data: unknown; isError: boolean }) {
  return query.isPending || (query.isFetching && query.data === undefined);
}
