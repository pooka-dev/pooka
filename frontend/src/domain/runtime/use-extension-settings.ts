"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  fetchExtensionSettings,
  updateExtensionSettings,
  type ExtensionSettings,
  type ExtensionSettingsUpdate,
} from "@/api/extensions";
import { useAuthStore } from "@/stores";

const queryKey = (userId: string | undefined) => ["workbench", userId, "runtime/extension-settings"] as const;

export function useExtensionSettings() {
  const userId = useAuthStore((state) => state.user?.id);
  return useQuery({
    queryKey: queryKey(userId),
    queryFn: ({ signal }) => fetchExtensionSettings(signal),
    staleTime: 10_000,
    retry: false,
  });
}

export function useUpdateExtensionSettings() {
  const userId = useAuthStore((state) => state.user?.id);
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: ExtensionSettingsUpdate) => updateExtensionSettings(body),
    onSuccess: (data: ExtensionSettings) => {
      queryClient.setQueryData(queryKey(userId), data);
      void queryClient.invalidateQueries({ queryKey: ["workbench", userId, "pseudonym-map"] });
    },
    retry: false,
  });
}
