"use client";

import { useMutation } from "@tanstack/react-query";
import { previewMasking } from "@/api/masking-preview";

/** Masks typed sample text on the device. gcTime 0 keeps the sample out of the cache after use. */
export function useMaskingPreview() {
  return useMutation({ mutationFn: previewMasking, gcTime: 0, retry: false });
}
