"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  chooseBrowserProfile,
  importBrowserProfile,
  readBrowserProfiles,
  type BrowserProfiles,
} from "@/api/browser-profiles";
import { useAuthStore } from "@/stores";

/** The ego lite profile whose sign-ins page reads and schedules use, and profile imports. */
export function useBrowserProfiles() {
  const userId = useAuthStore((state) => state.user?.id);
  const client = useQueryClient();
  const key = ["browser-profiles", userId];
  const query = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => readBrowserProfiles(signal),
    staleTime: 30_000,
    retry: false,
  });
  const store = (data: BrowserProfiles) => client.setQueryData(key, data);
  const choose = useMutation({ mutationFn: chooseBrowserProfile, onSuccess: store });
  const importProfile = useMutation({
    mutationFn: ({ browser, profile }: { browser: string; profile: string }) => importBrowserProfile(browser, profile),
    onSuccess: store,
  });
  return { query, choose, importProfile };
}
