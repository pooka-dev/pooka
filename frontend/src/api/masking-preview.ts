import { apiClient } from "@/lib/api-client";

export const MASKING_PREVIEW_LIMIT = 4_000;

export interface MaskingReplacement {
  token: string;
  kind: string;
  original: string;
  start: number;
  end: number;
}

export interface MaskingPreview {
  masked: string;
  replacements: MaskingReplacement[];
  ner_enabled: boolean;
  limit: number;
}

/** Masks sample text on this device with the CLI chat rules. The backend keeps nothing. */
export function previewMasking(text: string) {
  return apiClient.post<MaskingPreview>("/workbench/runtime/masking-preview", { text });
}
