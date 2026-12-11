"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { usePathname } from "next/navigation";
import {
  acknowledgeScopeNotice,
  readAnalytics,
  sendPageView,
  setAnalyticsConsent,
  type AnalyticsStatus,
} from "@/api/analytics";
import { useAuthStore } from "@/stores";

const key = (userId: string | undefined) => ["analytics", userId];

/** This installation's usage-statistics choice. The backend decides what may be sent. */
export function useAnalytics() {
  const userId = useAuthStore((state) => state.user?.id);
  const client = useQueryClient();
  const status = useQuery({
    queryKey: key(userId),
    queryFn: ({ signal }) => readAnalytics(signal),
    enabled: !!userId,
    staleTime: 60_000,
    retry: false,
  });
  const consent = useMutation({
    mutationFn: setAnalyticsConsent,
    onSuccess: (data: AnalyticsStatus) => client.setQueryData(key(userId), data),
  });
  const scopeNotice = useMutation({
    mutationFn: acknowledgeScopeNotice,
    onSuccess: (data: AnalyticsStatus) => client.setQueryData(key(userId), data),
  });
  return { status: status.data, error: status.error ?? consent.error, consent, scopeNotice };
}

/** Reports page changes only after opt-in; the backend keeps known page templates only. */
export function usePageViews() {
  const pathname = usePathname();
  const { status } = useAnalytics();
  const last = useRef<string | null>(null);
  const granted = status?.available === true && status.consent === "granted";
  useEffect(() => {
    if (!granted || !pathname || last.current === pathname) return;
    last.current = pathname;
    void sendPageView(pathname).catch(() => undefined);
  }, [granted, pathname]);
}
