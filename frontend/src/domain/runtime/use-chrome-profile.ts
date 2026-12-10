"use client";

import { useMutation } from "@tanstack/react-query";
import { openChromeProfile } from "@/api/browser-profiles";

export function useOpenChromeProfile() {
  return useMutation({ mutationFn: openChromeProfile });
}
