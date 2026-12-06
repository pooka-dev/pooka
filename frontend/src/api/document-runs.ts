import { apiClient } from "@/lib/api-client";

export interface RunReviewConfirmation {
  reviewed: true;
  body_sha256: string;
  destination: string;
}

export interface RunExecutionInput {
  engine: string;
  evidence_refs: string[];
  additional_terms?: string[];
  additional_aliases?: { alias: string; canonical: string; kind: string }[];
  allow_external: boolean;
  preview_id?: string;
  review_confirmation?: RunReviewConfirmation;
}

export const previewDocumentRun = (runPath: string, input: RunExecutionInput) =>
  apiClient.post<unknown>(runPath + "/preview", input);

export const executeDocumentRun = (runPath: string, input: RunExecutionInput) =>
  apiClient.post<unknown>(runPath + "/execute", input);
