import { useMutation } from "@tanstack/react-query";
import { completeDesktopSetup } from "@/api/desktop-setup";
import { useAuthStore } from "@/stores";

export function useCompleteDesktopSetup() {
  return useMutation({
    mutationFn: completeDesktopSetup,
    onSuccess: (updated) => useAuthStore.getState().setUser(updated),
  });
}
