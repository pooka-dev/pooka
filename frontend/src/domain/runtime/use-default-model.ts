"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { saveDefaultModel } from "@/api/default-models";
import { useAuthStore } from "@/stores";

/** Choose a chat runner's default model, then reread the runtime doctor that reports it. */
export function useDefaultModel(engine: string) {
  const userId = useAuthStore((state) => state.user?.id);
  const client = useQueryClient();
  return useMutation({
    mutationFn: (model: string | null) => saveDefaultModel(engine, model),
    onSuccess: () => client.invalidateQueries({ queryKey: ["workbench", userId, "runtime/doctor"] }),
    retry: false,
  });
}
