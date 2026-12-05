"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";
import { openEgoLiteInstall } from "@/api/installers";
import { useAuthStore } from "@/stores";

/** Opens ego lite's installer in a terminal; `recheck` rereads the runtime doctor afterwards. */
export function useEgoLiteInstall() {
  const userId = useAuthStore((state) => state.user?.id);
  const client = useQueryClient();
  const install = useMutation({ mutationFn: openEgoLiteInstall });
  const recheck = useCallback(
    () => client.invalidateQueries({ queryKey: ["workbench", userId, "runtime/doctor"] }),
    [client, userId],
  );
  return { install, recheck };
}
