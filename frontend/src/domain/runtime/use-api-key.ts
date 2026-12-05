"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { removeApiKey, saveApiKey, type ApiRunner } from "@/api/api-keys";
import { useAuthStore } from "@/stores";

/** Save or remove one provider's API key; either rereads the runtime doctor. */
export function useApiKey(engine: ApiRunner) {
  const userId = useAuthStore((state) => state.user?.id);
  const client = useQueryClient();
  const reread = () => client.invalidateQueries({ queryKey: ["workbench", userId, "runtime/doctor"] });
  // gcTime 0: the typed key is the mutation's variable, so it is not kept after the card unmounts.
  const save = useMutation({ mutationFn: (key: string) => saveApiKey(engine, key), onSuccess: reread, gcTime: 0 });
  const remove = useMutation({ mutationFn: () => removeApiKey(engine), onSuccess: reread });
  return { save, remove, error: save.error ?? remove.error };
}
