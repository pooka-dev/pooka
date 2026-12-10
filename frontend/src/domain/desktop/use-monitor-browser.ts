import { useMutation } from "@tanstack/react-query";
import { chooseMonitorBrowser } from "@/api/desktop-setup";
import { useAuthStore } from "@/stores";

/** Saves the default browser for web schedules and agent page reads on the user profile. */
export function useMonitorBrowser() {
  return useMutation({
    mutationFn: chooseMonitorBrowser,
    onSuccess: (updated) => useAuthStore.getState().setUser(updated),
  });
}
