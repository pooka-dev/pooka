"use client";

import { useQuery } from "@tanstack/react-query";
import { readDocumentTools } from "@/api/document-tools";
import { useAuthStore } from "@/stores";

/** OfficeCLI, kordoc (HWP/HWPX) and Archify: enabled, found and version on this device. */
export function useDocumentTools() {
  const userId = useAuthStore((state) => state.user?.id);
  return useQuery({
    queryKey: ["document-tools", userId],
    queryFn: ({ signal }) => readDocumentTools(signal),
    staleTime: 30_000,
    retry: false,
  });
}
